"""Calendar schedules publish inbox entries atomically. A due tick never sends to a desktop."""
import asyncio
import calendar
import hashlib
from datetime import datetime, timedelta, timezone
from typing import Literal
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from fastapi import APIRouter, HTTPException, Query
from pydantic import Field, model_validator
from sqlalchemy import delete, func, select, text

import database
from assistant_memory import Owner, owner_transaction
from assistant_models import Memory, Occurrence, Schedule
from models import Device, User, Workflow
from notification_store import emit, housekeeping
from schemas import CommandRequest, DeviceId, StrictModel

router = APIRouter(prefix="/assistant/schedules", tags=["Schedules"])


class Specification(StrictModel):
    kind: Literal["reminder", "workflow_review", "desktop"]
    label: str = Field(min_length=1, max_length=120)
    start: str = Field(max_length=32, description="Local ISO date and time without offset")
    zone: str = Field(max_length=80)
    recurrence: Literal["once", "daily", "weekly", "monthly"] = "once"
    interval: int = Field(default=1, ge=1, le=31)
    count: int = Field(default=1, ge=1, le=366)
    device_id: DeviceId | None = None
    command: CommandRequest | None = None

    @model_validator(mode="after")
    def valid(self):
        start = datetime.fromisoformat(self.start)
        if start.tzinfo or not 2000 <= start.year <= 2100:
            raise ValueError("Expected local calendar time")
        try:
            zone = ZoneInfo(self.zone)
        except (ValueError, ZoneInfoNotFoundError):
            raise ValueError("Unknown timezone") from None
        if self.recurrence == "once" and self.count != 1:
            raise ValueError("A one-time schedule has one occurrence")
        if self.kind == "desktop":
            if not self.device_id or not self.command:
                raise ValueError("Select device and command")
        elif self.device_id or self.command:
            raise ValueError("Desktop fields require a desktop schedule")
        return self

    def due(self, index):
        """Anchor to original wall time. Clamp month ends and choose fold zero."""
        local = datetime.fromisoformat(self.start)
        n = index * self.interval
        if self.recurrence == "monthly":
            year, month = divmod(local.year * 12 + local.month - 1 + n, 12)
            local = local.replace(year=year, month=month + 1,
                                  day=min(local.day, calendar.monthrange(year, month + 1)[1]))
        elif self.recurrence in {"daily", "weekly"}:
            local += timedelta(days=n * (7 if self.recurrence == "weekly" else 1))
        return local.replace(tzinfo=ZoneInfo(self.zone)).astimezone(timezone.utc).replace(tzinfo=None)


def device_ok(db, owner, device):
    return bool(db.scalar(select(Device.id).where(Device.user_id == owner, Device.device_id == device,
                                                 Device.revoked_at.is_(None))))


def generation(db, owner, device):
    digest = db.scalar(select(Device.device_token).where(Device.user_id == owner, Device.device_id == device,
                                                        Device.revoked_at.is_(None)))
    return hashlib.sha256(digest.encode()).hexdigest() if digest else None


def lookup(db, owner, identity):
    row = db.scalar(select(Schedule).where(Schedule.user_id == owner, Schedule.id == identity).with_for_update())
    if row is None:
        raise HTTPException(404, "Schedule unavailable")
    return row


def describe(row):
    return dict(id=row.id, state=row.state, next_at=row.next_at.replace(tzinfo=timezone.utc),
                remaining=row.remaining, specification=Specification.model_validate_json(row.specification))


def assign(db, row, user, spec):
    row.device_generation = generation(db, user.id, spec.device_id) if spec.device_id else None
    if spec.device_id and not row.device_generation:
        raise HTTPException(403, "Device unavailable")
    if spec.due(0) <= database.db_now(db):
        raise HTTPException(422, "First occurrence must be in the future")
    row.specification = spec.model_dump_json()
    row.credential_version = user.token_version
    row.state, row.remaining, row.next_at = "active", spec.count, spec.due(0)


@router.post("")
def create(body: Specification, user=Owner):
    with owner_transaction(user) as db:
        if db.scalar(select(func.count()).select_from(Schedule).where(Schedule.user_id == user.id)) >= 128:
            raise HTTPException(409, "Schedule capacity reached")
        row = Schedule(user_id=user.id)
        assign(db, row, user, body)
        db.add(row)
        db.flush()
        return describe(row)


@router.get("")
def schedules(user=Owner):
    with owner_transaction(user) as db:
        return [describe(row) for row in db.scalars(select(Schedule).where(Schedule.user_id == user.id))]


class InboxEntry(StrictModel):
    schedule_id: str
    label: str
    due_at: datetime
    outcome: str


@router.get("/inbox", response_model=list[InboxEntry])
def inbox(offset: int = Query(0, ge=0, le=100000), limit: int = Query(20, ge=1, le=100), user=Owner):
    with owner_transaction(user) as db:
        rows = db.execute(select(Occurrence, Schedule).join(Schedule, Schedule.id == Occurrence.schedule_id)
                          .where(Schedule.user_id == user.id)
                          .order_by(Occurrence.due_at.desc(), Occurrence.id.desc()).offset(offset).limit(limit))
        return [InboxEntry(schedule_id=s.id, label=Specification.model_validate_json(s.specification).label,
                           due_at=item.due_at.replace(tzinfo=timezone.utc), outcome=item.outcome)
                for item, s in rows]


@router.put("/{identity}")
def modify(identity: str, body: Specification, user=Owner):
    with owner_transaction(user) as db:
        row = lookup(db, user.id, identity)
        assign(db, row, user, body)
        invalidate_proposals(db, row)
        return describe(row)


def invalidate_proposals(db, row):
    for item in db.scalars(select(Occurrence).where(Occurrence.schedule_id == row.id,
                                                   Occurrence.outcome == "approval_requested")):
        item.outcome = "withdrawn"


@router.post("/{identity}/{operation}")
def transition(identity: str, operation: Literal["pause", "resume"], user=Owner):
    with owner_transaction(user) as db:
        row = lookup(db, user.id, identity)
        if not row.remaining or row.credential_version != user.token_version:
            raise HTTPException(409, "Schedule needs a new specification")
        row.state = "paused" if operation == "pause" else "active"
        if operation == "pause":
            invalidate_proposals(db, row)
        return describe(row)


@router.delete("/{identity}", status_code=204)
def cancel(identity: str, user=Owner):
    with owner_transaction(user) as db:
        db.delete(lookup(db, user.id, identity))


@router.get("/{identity}/history")
def history(identity: str, user=Owner):
    with owner_transaction(user) as db:
        lookup(db, user.id, identity)
        rows = db.scalars(select(Occurrence).where(Occurrence.schedule_id == identity)
                          .order_by(Occurrence.due_at.desc()).limit(366)).all()
        # The ledger may have committed even if the submitting HTTP process died.
        digests = {hashlib.sha256(("schedule-" + r.id).encode()).hexdigest(): r.id
                   for r in rows if r.outcome == "submission_reserved"}
        workflows = {}
        if digests:
            for flow in db.scalars(select(Workflow).where(Workflow.user_id == user.id,
                                   Workflow.operation == "scheduled", Workflow.key_digest.in_(digests.keys()))):
                workflows[digests[flow.key_digest]] = {"workflow_id":flow.id, "workflow_status":flow.status}
        return [dict(id=r.id, due_at=r.due_at.replace(tzinfo=timezone.utc), outcome=r.outcome,
                     pending_workflows=r.pending_workflows, workflow=workflows.get(r.id)) for r in rows]


def tick():
    with database.SessionLocal() as db, db.begin():
        if not database.distributed(db.get_bind()):
            db.execute(text("BEGIN IMMEDIATE"))
        now = database.db_now(db)
        db.execute(delete(Memory).where(Memory.expires_at <= now))
        housekeeping(db)
        if database.distributed(db.get_bind()):
            from pg_sessions import expire_routes
            expire_routes(db, now)
        due = select(Schedule).where(Schedule.state == "active", Schedule.next_at <= now)
        for row in db.scalars(due.order_by(Schedule.next_at).limit(16).with_for_update(skip_locked=True)):
            spec = Specification.model_validate_json(row.specification)
            user = db.get(User, row.user_id)
            if user is None or user.token_version != row.credential_version or (
                    spec.device_id and generation(db, row.user_id, spec.device_id) != row.device_generation):
                row.state = "paused"
                outcome = "authorization_expired"
            else:
                outcome = "missed" if now - row.next_at > timedelta(minutes=2) else {
                    "desktop": "approval_requested", "reminder": "reminder_due",
                    "workflow_review": "review_workflows"}[spec.kind]
            existing = db.scalar(select(Occurrence.id).where(Occurrence.schedule_id == row.id,
                                                             Occurrence.due_at == row.next_at))
            if not existing:
                count = None
                if outcome == "review_workflows":
                    count = db.scalar(select(func.count()).select_from(Workflow).where(
                        Workflow.user_id == row.user_id, Workflow.status.in_(("queued", "running"))))
                emit(db, row.user_id, 'schedule.' + outcome, row.id, row.next_at.isoformat())
                db.add(Occurrence(schedule_id=row.id, due_at=row.next_at, outcome=outcome, pending_workflows=count))
            while row.remaining and row.next_at <= now:
                row.remaining -= 1
                if row.remaining:
                    row.next_at = spec.due(spec.count - row.remaining)
            if not row.remaining:
                row.state = "finished"


@router.post("/{identity}/occurrences/{occurrence}/submit")
async def approve(identity: str, occurrence: str, user=Owner):
    from command_routes import submit
    from schemas import APICommandRequest
    with owner_transaction(user) as db:
        row = lookup(db, user.id, identity)
        item = db.scalar(select(Occurrence).where(Occurrence.schedule_id == row.id, Occurrence.id == occurrence))
        spec = Specification.model_validate_json(row.specification)
        if (not item or item.outcome != "approval_requested" or row.state == "paused"
                or database.db_now(db) - item.due_at > timedelta(minutes=5)
                or row.credential_version != user.token_version
                or not spec.device_id or row.device_generation != generation(db, user.id, spec.device_id)):
            raise HTTPException(409, "Proposal unavailable")
        # Consume before crossing the submission boundary. A crash cannot cause a second send.
        item.outcome = "submission_reserved"
        payload = APICommandRequest(device_id=spec.device_id, command=spec.command)
    return await submit(payload, user.id, "schedule-" + occurrence, "scheduled")


async def local_clock():
    from logger import event
    while True:
        try:
            await asyncio.to_thread(tick)
        except Exception:
            event("assistant_clock_unavailable")
        await asyncio.sleep(5)
