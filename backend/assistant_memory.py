"""Owner-scoped memory management and local retrieval."""
import re
from contextlib import contextmanager
from datetime import datetime, timedelta, timezone
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException
from pydantic import Field, model_validator
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError
from sqlalchemy import delete, select, text, update

import database
from assistant_models import Memory, MemorySettings
from dependencies import get_current_user
from models import User, Workflow
from schemas import StrictModel

router = APIRouter(prefix="/assistant/memory", tags=["Memory"])
Owner = Depends(get_current_user)


@contextmanager
def owner_transaction(user):
    with database.SessionLocal() as db, db.begin():
        if not database.distributed(db.get_bind()):
            db.execute(text("BEGIN IMMEDIATE"))
        current = db.scalar(select(User).where(User.id == user.id).with_for_update())
        if current is None or current.token_version != user.token_version:
            raise HTTPException(401, "Credential expired")
        yield db


class Policy(StrictModel):
    enabled: bool
    retention_days: int = Field(default=30, ge=1, le=365)


class Note(StrictModel):
    category: Literal["browser", "application", "device", "language", "length", "timezone",
                      "fact", "task", "routine", "project", "correction", "decision", "lesson", "workflow"]
    value: str = Field(min_length=1, max_length=160)
    importance: int = Field(default=3, ge=1, le=5)

    @model_validator(mode="after")
    def safe_note(self):
        # Only accept short, human-authored labels. Never build notes from tool payloads.
        value = self.value.strip()
        if self.category == "timezone":
            try:
                ZoneInfo(value)
            except (ValueError, ZoneInfoNotFoundError):
                raise ValueError("Unknown timezone") from None
            return self
        if not re.fullmatch(r"[\w -]+", value) or not value.strip():
            raise ValueError("Expected a short descriptive label")
        if re.search(r"(?i)\b(password|passphrase|secret|credential|bearer|token|api key)\b|\b(?:sk-|ghp_|AKIA)", value):
            raise ValueError("Credential-like content is unsuitable for memory")
        self.value = value
        return self


class StoredNote(Note):
    id: str
    source: str
    pending: bool
    created_at: datetime
    updated_at: datetime
    expires_at: datetime


def policy(db, user_id):
    return db.get(MemorySettings, user_id)


@router.get("/settings")
def settings(user=Owner):
    with owner_transaction(user) as db:
        row = policy(db, user.id)
        return Policy(enabled=bool(row and row.enabled), retention_days=row.retention_days if row else 30)


@router.put("/settings")
def configure(body: Policy, user=Owner):
    with owner_transaction(user) as db:
        row = policy(db, user.id)
        if row is None:
            row = MemorySettings(user_id=user.id)
            db.add(row)
        row.enabled, row.retention_days = body.enabled, body.retention_days
        cutoff = database.db_now(db) + timedelta(days=body.retention_days)
        db.execute(update(Memory).where(Memory.user_id == user.id, Memory.expires_at > cutoff).values(expires_at=cutoff))
        return body


def visible(db, user_id):
    return select(Memory).where(Memory.user_id == user_id, Memory.expires_at > database.db_now(db))


def view(row):
    result = {key: getattr(row, key) for key in StoredNote.model_fields}
    for key in ("created_at", "updated_at", "expires_at"):
        result[key] = result[key].replace(tzinfo=timezone.utc)
    return result


def ranked(db, user_id, query, limit=8):
    if not (config := policy(db, user_id)) or not config.enabled:
        return []
    words = set(re.findall(r"\w+", query.casefold()))
    from local_embeddings import embed
    query_vector = embed(query)
    scored = []
    for row in db.scalars(visible(db, user_id).where(Memory.pending.is_(False))):
        overlap = len(words.intersection(re.findall(r"\w+", (row.category + " " + row.value).casefold())))
        similarity = sum(a*b for a,b in zip(query_vector, embed(row.value))) if query_vector else 0
        if overlap or similarity >= 0.7:
            scored.append((overlap + max(0, similarity), row.importance, row.updated_at, row.id, row))
    return [view(item[-1]) for item in sorted(scored, reverse=True)[:limit]]


class NoteQuery(StrictModel):
    text: str = Field(min_length=1, max_length=256)


@router.post("/search", response_model=list[StoredNote])
def search(query: NoteQuery, user=Owner):
    with owner_transaction(user) as db:
        return ranked(db, user.id, query.text)


@router.get("", response_model=list[StoredNote])
@router.get("/export", response_model=list[StoredNote])
def listing(user=Owner):
    with owner_transaction(user) as db:
        return [view(row) for row in db.scalars(visible(db, user.id).order_by(Memory.created_at))]


def add_note(db, user_id, body, pending):
    config = policy(db, user_id)
    if not config or not config.enabled:
        raise HTTPException(409, "Enable memory first")
    now = database.db_now(db)
    db.execute(delete(Memory).where(Memory.user_id == user_id, Memory.expires_at <= now))
    if len(db.scalars(select(Memory.id).where(Memory.user_id == user_id).limit(256)).all()) >= 256:
        raise HTTPException(409, "Memory capacity reached")
    row = Memory(user_id=user_id, **body.model_dump(), pending=pending,
                 source="proposal" if pending else "user", created_at=now, updated_at=now,
                 expires_at=now + timedelta(days=config.retention_days))
    db.add(row)
    db.flush()
    return view(row)


@router.post("")
def create(body: Note, user=Owner):
    with owner_transaction(user) as db:
        return add_note(db, user.id, body, False)


@router.post("/proposals")
def propose(body: Note, user=Owner):
    with owner_transaction(user) as db:
        return add_note(db, user.id, body, True)


@router.post("/proposals/workflows/{workflow_id}")
def propose_episode(workflow_id: str, user=Owner):
    """Project an explicitly selected terminal workflow into a reviewable episode."""
    with owner_transaction(user) as db:
        flow = db.scalar(select(Workflow).where(Workflow.user_id == user.id, Workflow.id == workflow_id))
        if flow is None:
            raise HTTPException(404, "Workflow unavailable")
        if flow.finished_at is None:
            raise HTTPException(409, "Workflow still active")
        return add_note(db, user.id, Note(category="workflow", value=f"{flow.operation} workflow {flow.status}"), True)


def owned(db, user_id, identity):
    row = db.scalar(visible(db, user_id).where(Memory.id == identity))
    if row is None:
        raise HTTPException(404, "Memory unavailable")
    return row


@router.put("/{identity}")
def edit(identity: str, body: Note, user=Owner):
    with owner_transaction(user) as db:
        row = owned(db, user.id, identity)
        for key, value in body.model_dump().items():
            setattr(row, key, value)
        row.updated_at = database.db_now(db)
        return view(row)


@router.post("/{identity}/accept")
def accept(identity: str, user=Owner):
    with owner_transaction(user) as db:
        row = owned(db, user.id, identity)
        if not row.pending or not policy(db, user.id).enabled:
            raise HTTPException(409, "Proposal unavailable")
        row.pending = False
        row.updated_at = database.db_now(db)
        return view(row)


@router.delete("/{identity}", status_code=204)
def forget(identity: str, user=Owner):
    with owner_transaction(user) as db:
        db.delete(owned(db, user.id, identity))


@router.delete("", status_code=204)
def clear(user=Owner):
    with owner_transaction(user) as db:
        db.execute(delete(Memory).where(Memory.user_id == user.id))
