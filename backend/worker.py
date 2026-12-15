"""Independent, bounded workflow processing against PostgreSQL."""
import asyncio
import logging
import os
import signal
import sys
import time
from pathlib import Path
from uuid import uuid4

from fastapi import HTTPException

import database
import pg_queue
from command_routes import resolve_plan
from config import integer
from logger import event, quiet_third_party
from coordination_models import WorkerHeartbeat
from pg_schema import validate
from queue_crypto import cipher, reveal
from schemas import APICommandRequest, NaturalLanguageRequest, ReviewedPlan
from workflow_service import execute_workflow

CONCURRENCY = integer("WORKER_CONCURRENCY", 2, 1, 32)
POLL_SECONDS = 0.12


async def run_job(ticket):
    renewal_lost = asyncio.Event()

    async def renew():
        while True:
            await asyncio.sleep(pg_queue.LEASE.total_seconds() / 3)
            try:
                await asyncio.to_thread(pg_queue.renew, ticket)
            except Exception:
                renewal_lost.set()
                return

    renewal = asyncio.create_task(renew())
    details = None
    error = None
    try:
        request = reveal("submission", ticket.identity, ticket.request)
        natural = ticket.operation == "natural"
        payload = {"natural": NaturalLanguageRequest, "command": APICommandRequest, "scheduled": APICommandRequest,
                   "reviewed": ReviewedPlan}[ticket.operation].model_validate(request)
        if not await asyncio.to_thread(pg_queue.preflight, ticket):
            raise HTTPException(409, "Device is offline")
        plan = await resolve_plan(payload)
        if renewal_lost.is_set():
            raise pg_queue.LostLease()
        await asyncio.to_thread(pg_queue.save_plan, ticket, plan)
        sequence = 0

        async def run_step(command):
            nonlocal sequence
            if renewal_lost.is_set():
                raise pg_queue.LostLease()
            sequence += 1
            dispatch = await asyncio.to_thread(pg_queue.dispatch, ticket, sequence, command)
            while not renewal_lost.is_set():
                result = await asyncio.to_thread(pg_queue.read_step, ticket, dispatch)
                if result is not None:
                    return result
                await asyncio.sleep(POLL_SECONDS)
            raise pg_queue.LostLease()

        body = await execute_workflow(plan, run_step, natural and payload.continue_on_error,
                                      workflow_id=ticket.identity)
        details = {"code": 200, "body": body["steps"][0]["result"] if isinstance(payload, APICommandRequest) else body}
    except pg_queue.LostLease:
        event("worker_lease_lost", level=logging.WARNING, worker_id=ticket.owner, workflow_id=ticket.identity)
        return
    except HTTPException as exc:
        details = {"code": exc.status_code, "body": {"detail": exc.detail}}
        error = f"submission_{exc.status_code}"
    except pg_queue.RouteEnded:
        details = {"code": 409, "body": {"detail": "Device session ended"}}
        error = "device_session_ended"
    except Exception:
        details = {"code": 503, "body": {"detail": "Workflow interrupted; check history"}}
        error = "worker_interrupted"
    finally:
        renewal.cancel()
        await asyncio.gather(renewal, return_exceptions=True)
    try:
        status = await asyncio.to_thread(pg_queue.complete, ticket, details, error)
        event("worker_workflow_finished", worker_id=ticket.owner, workflow_id=ticket.identity, status=status)
    except Exception:
        event("worker_completion_deferred", level=logging.WARNING, worker_id=ticket.owner, workflow_id=ticket.identity)


def check_schema():
    if not database.distributed():
        raise RuntimeError("The workflow worker requires PostgreSQL")
    cipher()
    with database.engine.connect() as conn:
        validate(conn)


async def serve(stop, *, capacity=CONCURRENCY, owner=None):
    await asyncio.to_thread(check_schema)
    owner = owner or uuid4().hex
    event("worker_started", worker_id=owner)
    active = set()
    last_tick = 0
    try:
        while not stop.is_set():
            active = {task for task in active if not task.done()}
            try:
                if time.monotonic() - last_tick >= 1:
                    await asyncio.to_thread(pg_queue.heartbeat, owner)
                    from assistant_schedule import tick
                    await asyncio.to_thread(tick)
                    reaped = await asyncio.to_thread(pg_queue.sweep)
                    if reaped:
                        event("workflow_queue_reconciled", worker_id=owner, jobs=reaped)
                    last_tick = time.monotonic()
                if len(active) < capacity:
                    ticket = await asyncio.to_thread(pg_queue.claim, owner)
                    if ticket is not None:
                        active.add(asyncio.create_task(run_job(ticket)))
                        event("workflow_claimed", worker_id=owner, workflow_id=ticket.identity,
                              fence=ticket.fence, queue_wait_ms=ticket.queue_wait_ms)
                        continue
                await asyncio.sleep(POLL_SECONDS if len(active) < capacity else 0.2)
            except Exception:
                event("worker_database_unavailable", level=logging.WARNING, worker_id=owner)
                await asyncio.sleep(1)
    finally:
        if active:
            _, pending = await asyncio.wait(active, timeout=15)
            for task in pending:
                task.cancel()
            await asyncio.gather(*pending, return_exceptions=True)
        try:
            await asyncio.to_thread(pg_queue.retire, owner)
        except Exception:
            event("worker_retirement_deferred", level=logging.WARNING, worker_id=owner)
        event("worker_stopped", worker_id=owner)


async def main():
    quiet_third_party()
    stop = asyncio.Event()
    loop = asyncio.get_running_loop()
    owner = uuid4().hex
    health_file = os.getenv("WORKER_HEALTH_FILE")
    if health_file:
        Path(health_file).write_text(owner, encoding="ascii")
    for action in (signal.SIGTERM, signal.SIGINT):
        signal.signal(action, lambda *_: loop.call_soon_threadsafe(stop.set))
    try:
        await serve(stop, owner=owner)
    finally:
        await asyncio.to_thread(database.engine.dispose)


def healthy():
    owner = Path(os.environ["WORKER_HEALTH_FILE"]).read_text(encoding="ascii")
    with database.SessionLocal() as db:
        heartbeat = db.get(WorkerHeartbeat, owner)
        return heartbeat is not None and heartbeat.expires_at > database.db_now(db)


if __name__ == "__main__":
    try:
        if sys.argv[1:] == ["--health"]:
            raise SystemExit(0 if healthy() else 1)
        asyncio.run(main())
    except Exception:
        event("worker_startup_failed", level=logging.ERROR)
        raise SystemExit(1) from None
