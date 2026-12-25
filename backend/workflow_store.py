"""Durable workflow transitions. Shared ledger transitions for both database backends."""
import hashlib
import hmac
import json
from contextlib import contextmanager
from datetime import datetime, timedelta, timezone
from typing import Literal
from uuid import uuid4

from sqlalchemy import delete, select, text
from sqlalchemy.dialects.sqlite import insert as sqlite_insert
from sqlalchemy.dialects.postgresql import insert as pg_insert

from config import jwt_secret
from database import SessionLocal, db_now, distributed
from logger import event
from models import CommandLog, Workflow, WorkflowStep
from notification_store import emit

WorkflowStatus = Literal["queued", "running", "succeeded", "failed", "denied",
                         "outcome_unknown", "interrupted", "cancelled"]
ACTIVE = ("queued", "running")
RESULTS = {"success": "succeeded", "error": "failed", "denied": "denied",
           "timeout": "outcome_unknown", "unknown": "outcome_unknown"}
RETENTION = timedelta(days=30)


def now():
    return datetime.now(timezone.utc).replace(tzinfo=None)


@contextmanager
def writer():
    with SessionLocal.begin() as db:
        if not distributed(db.get_bind()):
            db.execute(text("BEGIN IMMEDIATE"))
        yield db


class KeyConflict(Exception):
    pass


def prune(db, stamp):
    db.execute(delete(Workflow).where(Workflow.finished_at < stamp - RETENTION))


def reserve(user_id, operation, payload, key):
    with writer() as db:
        stamp = db_now(db)
        prune(db, stamp)
        return reserve_in(db, user_id, operation, payload, key, stamp)


def reserve_in(db, user_id, operation, payload, key, stamp):
    identity = str(uuid4())
    digest = fingerprint = None
    if key is not None:
        digest = hashlib.sha256(key.encode()).hexdigest()
        secret = hmac.digest(jwt_secret().encode(), b"DeskBuddy/v2.2/request-fingerprint", "sha256")
        canonical = json.dumps(payload.model_dump(), sort_keys=True, separators=(",", ":"))
        fingerprint = hmac.new(secret, canonical.encode(), "sha256").hexdigest()
    insert = pg_insert if distributed(db.get_bind()) else sqlite_insert
    statement = insert(Workflow).values(
        id=identity, user_id=user_id, operation=operation, device_id=payload.device_id,
        key_digest=digest, fingerprint=fingerprint, status="queued",
        continue_on_error=getattr(payload, "continue_on_error", False),
        created_at=stamp, updated_at=stamp,
    ).on_conflict_do_nothing(index_elements=["user_id", "operation", "key_digest"]).returning(Workflow.id)
    if db.scalar(statement) is not None:
        return identity, "queued", True
    existing = db.scalars(select(Workflow).filter_by(
        user_id=user_id, operation=operation, key_digest=digest)).one()
    if not hmac.compare_digest(existing.fingerprint, fingerprint):
        raise KeyConflict
    return existing.id, existing.status, False


def steps(db, identity):
    return db.scalars(select(WorkflowStep).filter_by(workflow_id=identity)
                      .order_by(WorkflowStep.sequence)).all()


def save_plan(identity, plan):
    with writer() as db:
        save_plan_in(db, identity, plan)


def save_plan_in(db, identity, plan):
    flow = db.get(Workflow, identity)
    if flow.status != "queued":
        raise RuntimeError("Workflow already started or closed")
    for sequence, command in enumerate(plan.steps, 1):
        db.add(WorkflowStep(workflow_id=identity, sequence=sequence,
                            action=command.action, status="pending"))
    flow.status = "running"
    flow.started_at = flow.updated_at = db_now(db)


def step_at(plan, sequence):
    if not 1 <= sequence <= len(plan) or plan[sequence - 1].sequence != sequence:
        raise RuntimeError("Invalid workflow step")
    return plan[sequence - 1]


def dispatch(identity, sequence):
    with writer() as db:
        request_id, step_id = dispatch_in(db, identity, sequence)
    event("workflow_step_dispatch_marked", workflow_id=identity, step_id=step_id)
    return request_id


def dispatch_in(db, identity, sequence):
    flow = db.get(Workflow, identity)
    plan = steps(db, identity)
    step = step_at(plan, sequence)
    allowed = {"succeeded", "failed"} if flow.continue_on_error else {"succeeded"}
    if (flow.status != "running" or step.status != "pending" or
            any(previous.status not in allowed for previous in plan[:sequence - 1])):
        raise RuntimeError("Invalid dispatch transition")
    audit = CommandLog(user_id=flow.user_id, device_id=flow.device_id,
                       command_data=json.dumps({"action": step.action}), status="pending")
    db.add(audit)
    db.flush()
    step.log_id = audit.id
    step.status = "dispatching"
    step.started_at = flow.updated_at = db_now(db)
    step.request_id = str(uuid4())
    return step.request_id, step.id


def close(db, flow, plan, status, code, *, stamp=None):
    stamp = stamp or now()
    for step in plan:
        if step.status == "pending":
            step.status = "skipped"
            step.finished_at = stamp
    if status != 'cancelled':
        emit(db, flow.user_id, 'workflow.' + status, flow.id, status)
    flow.status = status
    flow.error_code = code
    flow.finished_at = flow.updated_at = stamp


def record(db, step, result, code):
    step.status = RESULTS[result]
    step.error_code = code
    step.finished_at = db_now(db)
    audit = db.get(CommandLog, step.log_id)
    audit.status = result
    audit.response_data = json.dumps({"status": result})


def finish(identity, sequence, request_id, result):
    with writer() as db:
        status, step_id = finish_in(db, identity, sequence, request_id, result)
    event("workflow_step_finished", workflow_id=identity, step_id=step_id,
          step_status=RESULTS[result], workflow_status=status)
    return status


def finish_in(db, identity, sequence, request_id, result):
    flow = db.get(Workflow, identity)
    plan = steps(db, identity)
    step = step_at(plan, sequence)
    if flow.status != "running" or step.status != "dispatching" or step.request_id != request_id:
        raise RuntimeError("Stale step result")
    code = None if result == "success" else result
    record(db, step, result, code)
    flow.updated_at = step.finished_at
    if step.status in {"denied", "outcome_unknown"} or (result == "error" and not flow.continue_on_error):
        close(db, flow, plan, step.status, code, stamp=step.finished_at)
    elif sequence == len(plan):
        failed = any(item.status == "failed" for item in plan)
        close(db, flow, plan, "failed" if failed else "succeeded", "step_failed" if failed else None,
              stamp=step.finished_at)
    return flow.status, step.id


def reconcile_one(db, flow, code):
    if flow.status in ACTIVE:
        plan = steps(db, flow.id)
        status = "interrupted"
        for step in plan:
            if step.status == "dispatching":
                record(db, step, "unknown", code)
                status = "outcome_unknown"
        close(db, flow, plan, status, code, stamp=db_now(db))
    return flow.status


def abort(identity, code):
    with writer() as db:
        flow = db.get(Workflow, identity)
        if flow.status == "queued":
            close(db, flow, [], "failed", code)
        return reconcile_one(db, flow, code)


def recover():
    with writer() as db:
        for flow in db.scalars(select(Workflow).where(Workflow.status.in_(ACTIVE))):
            reconcile_one(db, flow, "server_restart")
        prune(db, now())
