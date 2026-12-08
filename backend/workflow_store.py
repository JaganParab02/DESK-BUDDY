"""Durable workflow transitions. Each writer owns one short SQLite transaction."""
import hashlib
import hmac
import json
from contextlib import contextmanager
from datetime import datetime, timedelta, timezone
from typing import Literal
from uuid import uuid4

from sqlalchemy import delete, select, text
from sqlalchemy.dialects.sqlite import insert

from config import jwt_secret
from database import SessionLocal
from logger import api_logger
from models import CommandLog, Workflow, WorkflowStep

WorkflowStatus = Literal["queued", "running", "succeeded", "failed", "denied",
                         "outcome_unknown", "interrupted"]
ACTIVE = ("queued", "running")
RESULTS = {"success": "succeeded", "error": "failed", "denied": "denied",
           "timeout": "outcome_unknown", "unknown": "outcome_unknown"}
RETENTION = timedelta(days=30)


def now():
    return datetime.now(timezone.utc).replace(tzinfo=None)


@contextmanager
def writer():
    with SessionLocal.begin() as db:
        db.execute(text("BEGIN IMMEDIATE"))
        yield db


class KeyConflict(Exception):
    pass


def prune(db, stamp):
    db.execute(delete(Workflow).where(Workflow.finished_at < stamp - RETENTION))


def reserve(user_id, operation, payload, key):
    stamp = now()
    identity = str(uuid4())
    digest = fingerprint = None
    if key is not None:
        digest = hashlib.sha256(key.encode()).hexdigest()
        secret = hmac.digest(jwt_secret().encode(), b"DeskBuddy/v2.2/request-fingerprint", "sha256")
        canonical = json.dumps(payload.model_dump(), sort_keys=True, separators=(",", ":"))
        fingerprint = hmac.new(secret, canonical.encode(), "sha256").hexdigest()
    with writer() as db:
        prune(db, stamp)
        statement = insert(Workflow).values(
            id=identity, user_id=user_id, operation=operation, device_id=payload.device_id,
            key_digest=digest, fingerprint=fingerprint, status="queued",
            continue_on_error=getattr(payload, "continue_on_error", False),
            created_at=stamp, updated_at=stamp,
        ).on_conflict_do_nothing(index_elements=["user_id", "operation", "key_digest"])
        if db.execute(statement).rowcount == 1:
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
        flow = db.get(Workflow, identity)
        if flow.status != "queued":
            raise RuntimeError("Workflow already started or closed")
        for sequence, command in enumerate(plan.steps, 1):
            db.add(WorkflowStep(workflow_id=identity, sequence=sequence,
                                action=command.action, status="pending"))
        flow.status = "running"
        flow.started_at = flow.updated_at = now()


def step_at(plan, sequence):
    if not 1 <= sequence <= len(plan) or plan[sequence - 1].sequence != sequence:
        raise RuntimeError("Invalid workflow step")
    return plan[sequence - 1]


def dispatch(identity, sequence):
    with writer() as db:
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
        step.started_at = flow.updated_at = now()
        step.request_id = str(uuid4())
        request_id = step.request_id
        step_id = step.id
    api_logger.info("workflow_id=%s step_id=%d status=dispatching", identity, step_id)
    return request_id


def close(flow, plan, status, code):
    stamp = now()
    for step in plan:
        if step.status == "pending":
            step.status = "skipped"
            step.finished_at = stamp
    flow.status = status
    flow.error_code = code
    flow.finished_at = flow.updated_at = stamp


def record(db, step, result, code):
    step.status = RESULTS[result]
    step.error_code = code
    step.finished_at = now()
    audit = db.get(CommandLog, step.log_id)
    audit.status = result
    audit.response_data = json.dumps({"status": result})


def finish(identity, sequence, request_id, result):
    with writer() as db:
        flow = db.get(Workflow, identity)
        plan = steps(db, identity)
        step = step_at(plan, sequence)
        if flow.status != "running" or step.status != "dispatching" or step.request_id != request_id:
            raise RuntimeError("Stale step result")
        code = None if result == "success" else result
        record(db, step, result, code)
        flow.updated_at = step.finished_at
        if step.status in {"denied", "outcome_unknown"} or (result == "error" and not flow.continue_on_error):
            close(flow, plan, step.status, code)
        elif sequence == len(plan):
            failed = any(item.status == "failed" for item in plan)
            close(flow, plan, "failed" if failed else "succeeded", "step_failed" if failed else None)
        status = flow.status
        step_id = step.id
    api_logger.info("workflow_id=%s step_id=%d step_status=%s workflow_status=%s",
                    identity, step_id, RESULTS[result], status)
    return status


def reconcile_one(db, flow, code):
    if flow.status in ACTIVE:
        plan = steps(db, flow.id)
        status = "interrupted"
        for step in plan:
            if step.status == "dispatching":
                record(db, step, "unknown", code)
                status = "outcome_unknown"
        close(flow, plan, status, code)
    return flow.status


def abort(identity, code):
    with writer() as db:
        flow = db.get(Workflow, identity)
        if flow.status == "queued":
            close(flow, [], "failed", code)
        return reconcile_one(db, flow, code)


def recover():
    with writer() as db:
        for flow in db.scalars(select(Workflow).where(Workflow.status.in_(ACTIVE))):
            reconcile_one(db, flow, "server_restart")
        prune(db, now())
