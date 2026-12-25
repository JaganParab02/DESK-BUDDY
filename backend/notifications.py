"""Transactional owner notifications. Only fixed messages and resource identifiers cross the API."""
from datetime import datetime, timezone
from typing import Literal

from fastapi import APIRouter, HTTPException, Query
from pydantic import Field
from sqlalchemy import delete, func, select, update

from assistant_memory import Owner, owner_transaction
from assistant_models import Alert, MutedGroup
from notification_store import MESSAGES, cutoff
from schemas import StrictModel

router = APIRouter(prefix="/notifications", tags=["Notifications"])
Group = Literal["workflow", "device", "credential", "schedule"]


class Preferences(StrictModel):
    muted: list[Group] = Field(max_length=4)


class NotificationEntry(StrictModel):
    id: str
    category: str
    title: str
    description: str
    resource: str
    read: bool
    timestamp: datetime


class NotificationFeed(StrictModel):
    items: list[NotificationEntry]
    more: bool
    unread: int
    muted: list[Group]


@router.get("", response_model=NotificationFeed)
def center(offset: int = Query(0, ge=0, le=100000), user=Owner):
    with owner_transaction(user) as db:
        visible = (Alert.owner == user.id, Alert.created_at > cutoff(db))
        rows = db.scalars(select(Alert).where(*visible).order_by(Alert.created_at.desc(), Alert.id.desc())
                          .offset(offset).limit(21)).all()
        return {"items": [dict(id=r.id, category=r.category, title=MESSAGES[r.category][0],
                               description=MESSAGES[r.category][1], resource=r.resource, read=r.seen,
                               timestamp=r.created_at.replace(tzinfo=timezone.utc)) for r in rows[:20]],
                "more": len(rows) > 20,
                "unread": db.scalar(select(func.count(Alert.id)).where(*visible, Alert.seen.is_(False))),
                "muted": db.scalars(select(MutedGroup.group_name).where(MutedGroup.owner == user.id)).all()}


@router.put("/preferences")
def preferences(body: Preferences, user=Owner):
    with owner_transaction(user) as db:
        db.execute(delete(MutedGroup).where(MutedGroup.owner == user.id))
        db.add_all(MutedGroup(owner=user.id, group_name=name) for name in set(body.muted))
    return body


@router.post("/read-all")
def mark_all(user=Owner):
    with owner_transaction(user) as db:
        db.execute(update(Alert).where(Alert.owner == user.id, Alert.seen.is_(False)).values(seen=True))
    return {"read": True}


@router.post("/{identity}/read")
def mark_read(identity: str, user=Owner):
    with owner_transaction(user) as db:
        changed = db.execute(update(Alert).where(Alert.owner == user.id, Alert.id == identity,
                                                 Alert.created_at > cutoff(db)).values(seen=True))
        if not changed.rowcount:
            raise HTTPException(404, "Notification unavailable")
    return {"read": True}
