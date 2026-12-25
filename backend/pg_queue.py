"""PostgreSQL workflow queue, renewable ownership, and durable socket handoff."""
from dataclasses import dataclass
from datetime import timedelta, timezone

from sqlalchemy import delete, exists, func, or_, select, update
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import aliased

import database
import pg_sessions
import workflow_store as store
from config import integer, settings
from coordination_models import DeviceRoute, Job, WorkerHeartbeat
from models import Device, Workflow
from queue_crypto import reveal, seal
from schemas import COMMAND_ADAPTER

SCHEDULER = 24403
LEASE = timedelta(seconds=integer("WORKFLOW_LEASE_SECONDS", 15, 6, 60))
QUEUE_AGE = timedelta(seconds=integer("QUEUE_MAX_AGE", 120, 5, 3600))
REPLY_AGE = timedelta(seconds=30)
QUEUE_CAPACITY = integer("QUEUE_CAPACITY", 256, 1, 10000)


class QueueFull(Exception):
    pass


class LostLease(Exception):
    pass


class RouteEnded(Exception):
    pass


@dataclass(frozen=True)
class Claim:
    identity: str
    owner: str
    fence: int
    operation: str
    request: bytes
    queue_wait_ms: int


def enqueue(user_id, operation, payload, key, wants_reply):
    with database.SessionLocal.begin() as db:
        database.transaction_lock(db, SCHEDULER)
        now = database.db_now(db)
        identity, status, fresh = store.reserve_in(db, user_id, operation, payload, key, now)
        if fresh:
            if db.scalar(select(func.count()).select_from(Job)) >= QUEUE_CAPACITY:
                raise QueueFull()
            db.add(Job(workflow_id=identity, device_id=payload.device_id, created_at=now,
                       phase="queued", wants_reply=wants_reply,
                       request=seal("submission", identity, payload.model_dump())))
        return identity, status, fresh


def claim(owner):
    with database.SessionLocal.begin() as db:
        # This short scheduling lock serializes per-device contention and
        # capacity checks. Execution, provider calls and sends are concurrent.
        database.transaction_lock(db, SCHEDULER)
        now = database.db_now(db)
        active = aliased(Job)
        job = db.scalar(select(Job).where(Job.phase == "queued", Job.created_at > now - QUEUE_AGE,
                         ~exists(select(active.workflow_id).where(active.device_id == Job.device_id,
                                                                  active.owner.is_not(None))))
                         .order_by(Job.created_at, Job.workflow_id).limit(1)
                         .with_for_update(skip_locked=True))
        if job is None:
            return None
        job.owner = owner
        job.fence += 1
        job.lease_until = now + LEASE
        job.phase = "claimed"
        flow = db.get(Workflow, job.workflow_id)
        return Claim(job.workflow_id, owner, job.fence, flow.operation, job.request,
                     round((now - job.created_at).total_seconds() * 1000))


def heartbeat(owner):
    with database.SessionLocal.begin() as db:
        now = database.db_now(db)
        statement = insert(WorkerHeartbeat).values(owner=owner, expires_at=now + LEASE)
        db.execute(statement.on_conflict_do_update(index_elements=["owner"],
                                                  set_={"expires_at": now + LEASE}))


def heartbeat_active(db):
    return db.scalar(select(func.count(WorkerHeartbeat.owner))
                     .where(WorkerHeartbeat.expires_at > database.db_now(db)))


def retire(owner):
    with database.SessionLocal.begin() as db:
        now = database.db_now(db)
        db.execute(update(Job).where(Job.owner == owner).values(lease_until=now))
        db.execute(delete(WorkerHeartbeat).where(WorkerHeartbeat.owner == owner))


def locked_job(db, identity):
    return db.get(Job, identity, with_for_update=True)


def owns(job, ticket, now):
    return job is not None and job.owner == ticket.owner and job.fence == ticket.fence and job.lease_until > now


def owned_job(db, ticket):
    job = locked_job(db, ticket.identity)
    now = database.db_now(db)
    if not owns(job, ticket, now):
        raise LostLease()
    return job, now


def renew(ticket):
    with database.SessionLocal.begin() as db:
        job, now = owned_job(db, ticket)
        job.lease_until = now + LEASE


def preflight(ticket):
    with database.SessionLocal.begin() as db:
        job, now = owned_job(db, ticket)
        flow = db.get(Workflow, ticket.identity)
        device = db.scalar(select(Device).where(Device.device_id == job.device_id))
        if device is None or device.revoked_at is not None or device.user_id != flow.user_id:
            raise RouteEnded()
        route = pg_sessions.current(db, job.device_id, now)
        if route is None:
            return False
        job.session_id, job.generation = route.session_id, route.generation
        return True


def route_valid(db, job, now):
    route = pg_sessions.current(db, job.device_id, now)
    return pg_sessions.matches(route, job.session_id, job.generation)


def save_plan(ticket, plan):
    with database.SessionLocal.begin() as db:
        job, now = owned_job(db, ticket)
        if not route_valid(db, job, now):
            raise RouteEnded()
        store.save_plan_in(db, job.workflow_id, plan)
        job.request = None


def dispatch(ticket, sequence, command):
    with database.SessionLocal.begin() as db:
        job, now = owned_job(db, ticket)
        if job.phase != "claimed" or not route_valid(db, job, now):
            raise RouteEnded()
        dispatch_id, _ = store.dispatch_in(db, job.workflow_id, sequence)
        job.step_sequence = sequence
        job.dispatch_id = dispatch_id
        job.deadline = now + timedelta(seconds=settings.command_timeout)
        job.command = seal("dispatch", dispatch_id, command)
        job.result = None
        job.phase = "ready"
        return dispatch_id


def read_step(ticket, dispatch_id):
    with database.SessionLocal.begin() as db:
        job, now = owned_job(db, ticket)
        if job.dispatch_id != dispatch_id:
            raise LostLease()
        if job.result is not None:
            return reveal("result", dispatch_id, job.result)
        if job.deadline > now and route_valid(db, job, now):
            return None
        result = {"status": "unknown", "message": "Delivery or execution outcome may be unknown"}
        finish_step(db, job, result)
        return result


def finish_step(db, job, result):
    store.finish_in(db, job.workflow_id, job.step_sequence, job.dispatch_id, result["status"])
    response = result if job.wants_reply else {"status": result["status"]}
    job.result = seal("result", job.dispatch_id, response)
    job.command = None
    job.phase = "claimed"


def clear_job(db, job, now, reply=None):
    if job.wants_reply and reply is not None:
        job.reply = seal("reply", job.workflow_id, reply)
        job.available_until = now + REPLY_AGE
        job.phase = "complete"
        job.owner = job.lease_until = job.session_id = job.generation = None
        job.request = job.command = job.result = None
        job.dispatch_id = job.deadline = job.step_sequence = None
    else:
        db.delete(job)


def complete(ticket, response, error_code=None):
    with database.SessionLocal.begin() as db:
        job, now = owned_job(db, ticket)
        flow = db.get(Workflow, ticket.identity)
        if error_code:
            if flow.status == "queued":
                store.close(db, flow, [], "failed", error_code, stamp=now)
            else:
                store.reconcile_one(db, flow, error_code)
        response["body"]["workflow_id"] = ticket.identity
        response["body"]["workflow_status"] = flow.status
        clear_job(db, job, now, response)
        return flow.status


def read_reply(identity):
    with database.SessionLocal.begin() as db:
        job = locked_job(db, identity)
        flow = db.get(Workflow, identity)
        if job is None:
            return {"code": 200, "body": {"workflow_id": identity, "workflow_status": flow.status}}
        if job.phase == "complete":
            now = database.db_now(db)
            if job.available_until > now:
                reply = reveal("reply", identity, job.reply)
            else:
                reply = {"code": 200, "body": {"workflow_id": identity, "workflow_status": flow.status}}
            db.delete(job)
            return reply
        return None


def cancel(identity, user_id):
    with database.SessionLocal.begin() as db:
        job = locked_job(db, identity)
        flow = db.get(Workflow, identity)
        if flow is None or flow.user_id != user_id:
            return None
        if flow.status == "cancelled":
            return True
        if job is None or flow.status != "queued":
            return False
        stamp = database.db_now(db)
        store.close(db, flow, [], "cancelled", "cancelled_before_dispatch", stamp=stamp)
        clear_job(db, job, stamp, {"code": 409, "body": {"detail": "Workflow cancelled",
                  "workflow_id": identity, "workflow_status": "cancelled"}})
        return True


def sweep():
    with database.SessionLocal.begin() as db:
        now = database.db_now(db)
        stale = db.scalars(select(Job).where(or_(
            Job.lease_until <= now, Job.available_until <= now,
            (Job.phase == "queued") & (Job.created_at <= now - QUEUE_AGE)))
            .order_by(Job.created_at, Job.workflow_id).limit(64).with_for_update(skip_locked=True)).all()
        for job in stale:
            flow = db.get(Workflow, job.workflow_id)
            if flow.status == "queued" and job.created_at > now - QUEUE_AGE:
                # Only unplanned work can be requeued. Its dispatch ledger is empty.
                job.phase = "queued"
                job.owner = job.lease_until = job.session_id = job.generation = None
            else:
                if flow.status in store.ACTIVE:
                    store.reconcile_one(db, flow, "queue_expired" if job.phase == "queued" else "lease_expired")
                db.delete(job)
        db.execute(delete(WorkerHeartbeat).where(WorkerHeartbeat.expires_at <= now))
        store.prune(db, now)
        return len(stale)


def ready_dispatches(instance, maximum):
    with database.SessionLocal() as db:
        now = database.db_now(db)
        return db.execute(select(Job.workflow_id, Job.dispatch_id, Job.device_id, Job.session_id)
                          .join(DeviceRoute, DeviceRoute.device_id == Job.device_id)
                          .where(Job.phase == "ready", Job.deadline > now, Job.lease_until > now,
                                 DeviceRoute.instance_id == instance, DeviceRoute.session_id == Job.session_id,
                                 DeviceRoute.generation == Job.generation, DeviceRoute.expires_at > now)
                          .order_by(Job.deadline).limit(maximum)).all()


def lock_delivery(db, connection, identity, dispatch_id, phase):
    device = pg_sessions.lock_device(db, connection.device_id)
    if device is None or device.revoked_at is not None:
        return None
    job = locked_job(db, identity)
    now = database.db_now(db)
    route = pg_sessions.current(db, connection.device_id, now)
    if (job is None or job.device_id != connection.device_id or job.dispatch_id != dispatch_id
            or job.phase != phase or job.owner is None or job.lease_until <= now or job.deadline <= now
            or not pg_sessions.matches(route, connection.session, connection.generation)
            or route.instance_id != connection.instance
            or job.session_id != connection.session or job.generation != connection.generation):
        return None
    if db.get(Workflow, identity).user_id != device.user_id:
        return None
    return job, now, route


def offer(connection, identity, dispatch_id):
    with database.SessionLocal.begin() as db:
        locked = lock_delivery(db, connection, identity, dispatch_id, "ready")
        if locked is None:
            return False
        job, _, _ = locked
        # Commit the attempt before the socket can observe anything.
        job.phase = "offered"
        return True


def send_offered(connection, identity, dispatch_id, sender):
    with database.SessionLocal.begin() as db:
        locked = lock_delivery(db, connection, identity, dispatch_id, "offered")
        if locked is None:
            return False
        locked[0].phase = "sending"
    with database.SessionLocal.begin() as db:
        locked = lock_delivery(db, connection, identity, dispatch_id, "sending")
        if locked is None:
            return False
        job, _, route = locked
        if job.command is None:
            return False
        command = COMMAND_ADAPTER.validate_python(reveal("dispatch", dispatch_id, job.command)).model_dump()
        job.command = None
        expires = min(job.deadline, job.lease_until, route.expires_at, route.session_expires_at)
        seconds_left = (expires - database.db_now(db)).total_seconds()
        if seconds_left <= 0:
            return False
        # The bounded transport write holds device and job locks. A revocation
        # or lease transfer cannot commit through a validated in-flight send.
        sender({**command, "request_id": dispatch_id,
                "expires_at": job.deadline.replace(tzinfo=timezone.utc).timestamp()}, seconds_left)
        job.phase = "sent"
        return True


def receive_result(connection, dispatch_id, result):
    with database.SessionLocal.begin() as db:
        identity = db.scalar(select(Job.workflow_id).where(Job.dispatch_id == dispatch_id))
        if identity is None:
            return False
        locked = lock_delivery(db, connection, identity, dispatch_id, "sent")
        if locked is None:
            return False
        job, _, _ = locked
        # An acknowledgement can only follow the transport transaction clearing
        # the one-shot ciphertext. A crash or failed commit remains uncertain.
        if job.command is not None:
            return False
        finish_step(db, job, result)
        return True


def metrics():
    with database.SessionLocal() as db:
        now = database.db_now(db)
        phases = dict(db.execute(select(Job.phase, func.count()).group_by(Job.phase)).all())
        durations = db.execute(select(
            func.avg(func.extract("epoch", Workflow.started_at - Workflow.created_at)),
            func.avg(func.extract("epoch", Workflow.finished_at - Workflow.started_at)),
            func.count().filter(Workflow.status == "outcome_unknown"),
        ).where(Workflow.created_at >= now - timedelta(hours=1))).one()
        return {"queue_depth": phases.get("queued", 0),
                "active_workflows": sum(phases.get(phase, 0) for phase in ("claimed", "ready", "offered", "sending", "sent")),
                "active_device_connections": db.scalar(select(func.count()).select_from(DeviceRoute)
                                                        .where(DeviceRoute.expires_at > now)),
                "active_workers": heartbeat_active(db),
                "mean_queue_and_plan_seconds": float(durations[0] or 0),
                "mean_execution_seconds": float(durations[1] or 0),
                "unknown_workflows_last_hour": durations[2]}
