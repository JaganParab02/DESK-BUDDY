"""Integration tests against an explicitly supplied disposable PostgreSQL service."""
import asyncio
import os
import secrets
import sqlite3
import subprocess
import sys
import time
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing, contextmanager
from dataclasses import dataclass, field
from datetime import timedelta
from pathlib import Path
from uuid import uuid4

import pytest
from sqlalchemy import create_engine, select, text
from sqlalchemy.engine import make_url
from sqlalchemy.orm import sessionmaker


@dataclass
class DisposableDatabase:
    engine: object
    url: str = field(repr=False)
    key: str = field(repr=False)


def test_fixture_bootstraps_without_private_configuration():
    if not os.getenv("DESKBUDDY_TEST_POSTGRES_URL"):
        pytest.skip("Set DESKBUDDY_TEST_POSTGRES_URL to a disposable PostgreSQL server")
    # A fresh interpreter prevents earlier API tests from masking import order.
    script = """
import os
import runpy
from contextlib import closing
from unittest.mock import patch
import pytest

os.environ.pop("JWT_SECRET_KEY", None)
os.environ.pop("QUEUE_ENCRYPTION_KEY", None)
os.environ["DATABASE_URL"] = "sqlite://"
with patch("dotenv.load_dotenv", return_value=False):
    from config import jwt_secret
    with pytest.raises(RuntimeError):
        jwt_secret()
    fixture = runpy.run_path("tests/test_postgres.py")["postgres"]
    with pytest.MonkeyPatch.context() as monkeypatch:
        with closing(fixture.__wrapped__(monkeypatch)) as setup:
            next(setup)
            import auth
            assert auth.SECRET_KEY == os.environ["JWT_SECRET_KEY"]
            assert len(auth.SECRET_KEY) >= 32
"""
    result = subprocess.run([sys.executable, "-c", script],
                            cwd=Path(__file__).resolve().parents[1],
                            capture_output=True, text=True, timeout=20,
                            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    assert result.returncode == 0, result.stdout + result.stderr


@pytest.fixture
def postgres(monkeypatch):
    url = os.getenv("DESKBUDDY_TEST_POSTGRES_URL")
    if not url:
        pytest.skip("Set DESKBUDDY_TEST_POSTGRES_URL to a disposable PostgreSQL server")
    # auth validates and captures this key when device_routes imports it.
    monkeypatch.setenv("JWT_SECRET_KEY", "ephemeral-postgres-fixture-" + secrets.token_urlsafe(48))
    import database
    import device_routes
    import pg_schema
    from queue_crypto import cipher

    admin = create_engine(make_url(url).set(drivername="postgresql+psycopg"),
                          isolation_level="AUTOCOMMIT", hide_parameters=True)
    name = f"deskbuddy_test_{uuid4().hex}"
    with admin.connect() as connection:
        connection.execute(text(f"CREATE DATABASE {name}"))
    test_url = make_url(url).set(database=name).render_as_string(hide_password=False)
    engine = database.build_engine(test_url)
    key = secrets.token_urlsafe(32)
    try:
        # Two migrators contend on the real PostgreSQL advisory lock.
        with ThreadPoolExecutor(2) as pool:
            list(pool.map(lambda _: pg_schema.migrate(engine), range(2)))
        monkeypatch.setenv("QUEUE_ENCRYPTION_KEY", key)
        cipher.cache_clear()
        monkeypatch.setattr(database, "engine", engine)
        factory = sessionmaker(engine, autoflush=False)
        monkeypatch.setattr(database, "SessionLocal", factory)
        monkeypatch.setattr(device_routes, "SessionLocal", factory)
        yield DisposableDatabase(engine, test_url, key)
    finally:
        cipher.cache_clear()
        engine.dispose()
        with admin.connect() as connection:
            connection.execute(text(f"DROP DATABASE {name} WITH (FORCE)"))
        admin.dispose()


def test_assistant_scheduler_contention_restart_and_revocation(postgres):
    import database
    from assistant_schedule import Specification, assign, tick
    from assistant_models import Alert, Occurrence, Schedule
    from models import User
    seed()
    with database.SessionLocal.begin() as db:
        user = db.get(User, 17)
        stamp = database.db_now(db)
        row = Schedule(user_id=user.id)
        spec = Specification(kind="desktop", label="Check device", device_id="DEV_FIXTURE",
                             command={"action":"get_system_status"}, zone="UTC",
                             start=(stamp + timedelta(days=1)).isoformat(), recurrence="daily", count=3)
        assign(db, row, user, spec)
        row.next_at = stamp
        db.add(row)
        db.flush()
        identity = row.id
    with ThreadPoolExecutor(2) as pool:
        list(pool.map(lambda _: tick(), range(2)))
    tick()
    with database.SessionLocal.begin() as db:
        assert db.scalars(select(Occurrence.outcome)).all() == ["approval_requested"]
        assert db.scalars(select(Alert.category)).all() == ["schedule.approval_requested"]
        db.get(User, 17).token_version = "changed"
        db.get(Schedule, identity).next_at = database.db_now(db)
    tick()
    with database.SessionLocal() as db:
        assert db.get(Schedule, identity).state == "paused"
        assert set(db.scalars(select(Occurrence.outcome))) == {"authorization_expired","approval_requested"}


def seed():
    import database
    from device_credentials import hash_device_token
    from models import Device, User

    with database.SessionLocal.begin() as db:
        db.add(User(id=17, username="owner", email="owner@example.com", hashed_password="synthetic"))
        db.flush()
        db.add(Device(user_id=17, device_id="DEV_FIXTURE", device_name="Fixture",
                      device_token=hash_device_token("fixture-token"), status="offline"))


def queue_request(key="request", wants_reply=True):
    import pg_queue
    from schemas import APICommandRequest

    payload = APICommandRequest(device_id="DEV_FIXTURE", command={"action": "search_file", "query": "private-fixture"})
    return pg_queue.enqueue(17, "command", payload, key, wants_reply)


def expire(identity):
    import database
    from coordination_models import Job

    with database.SessionLocal.begin() as db:
        db.get(Job, identity).lease_until = database.db_now(db) - timedelta(seconds=1)


def test_concurrent_idempotency_claim_renew_and_cancel(postgres, monkeypatch):
    import database
    import pg_queue
    from coordination_models import Job
    from models import Workflow

    seed()
    with ThreadPoolExecutor(8) as pool:
        submissions = list(pool.map(lambda _: queue_request(), range(8)))
    assert len({value[0] for value in submissions}) == 1
    assert sum(value[2] for value in submissions) == 1
    identity = submissions[0][0]
    second, _, _ = queue_request("second")
    monkeypatch.setattr(pg_queue, "QUEUE_CAPACITY", 2)
    with pytest.raises(pg_queue.QueueFull):
        queue_request("rejected")
    with database.SessionLocal() as db:
        assert len(db.scalars(select(Workflow)).all()) == 2
        assert b"private-fixture" not in db.get(Job, identity).request
    with ThreadPoolExecutor(5) as pool:
        tickets = list(pool.map(pg_queue.claim, map(str, range(5))))
    assert sum(ticket is not None for ticket in tickets) == 1
    first = next(ticket for ticket in tickets if ticket is not None)
    assert first.identity == identity
    pg_queue.renew(first)
    expire(identity)
    assert pg_queue.sweep() == 1
    second_owner = pg_queue.claim("new")
    assert second_owner.identity == identity and second_owner.fence > first.fence
    with pytest.raises(pg_queue.LostLease):
        pg_queue.renew(first)
    assert pg_queue.cancel(identity, 99) is None
    assert pg_queue.cancel(identity, 17)
    with pytest.raises(pg_queue.LostLease):
        pg_queue.preflight(second_owner)
    assert pg_queue.claim("new").identity == second


def test_notification_deduplication_across_transactions(postgres):
    import database
    from assistant_models import Alert
    from notification_store import emit
    seed()
    def produce(_):
        with database.SessionLocal.begin() as db:
            emit(db, 17, "workflow.succeeded", "fixture-workflow", "succeeded")
    with ThreadPoolExecutor(4) as pool:
        list(pool.map(produce, range(8)))
    with database.SessionLocal() as db:
        row, = db.scalars(select(Alert)).all()
        assert row.owner == 17 and row.category == "workflow.succeeded" and not row.seen


def test_expired_gateway_presence_is_published_once(postgres):
    import database
    import pg_sessions
    from assistant_models import Alert
    from assistant_schedule import tick
    from coordination_models import DeviceRoute
    from models import Device

    seed()
    connection = pg_sessions.register("DEV_FIXTURE", "fixture-token", "test-gateway")
    with database.SessionLocal.begin() as db:
        db.get(DeviceRoute, connection.device_id).expires_at = database.db_now(db) - timedelta(seconds=1)
    with ThreadPoolExecutor(2) as pool:
        list(pool.map(lambda _: tick(), range(2)))
    pg_sessions.detach(connection)
    with database.SessionLocal() as db:
        assert db.scalar(select(Device.status)) == "offline"
        assert sorted(db.scalars(select(Alert.category))) == ["device.offline", "device.online"]


def test_workspace_planning_projection(postgres, monkeypatch):
    import database
    import pg_queue
    import pg_sessions
    import workflow_routes
    from models import User
    from schemas import NaturalLanguageRequest, WorkflowPlan

    seed()
    monkeypatch.setattr(workflow_routes, "SessionLocal", database.SessionLocal)
    with database.SessionLocal() as db:
        owner = db.get(User, 17)
    payload = NaturalLanguageRequest(device_id="DEV_FIXTURE", text="synthetic request")
    identity, _, _ = pg_queue.enqueue(owner.id, "natural", payload, "planning-review", False)
    assert workflow_routes.detail(identity, owner)["phase"] == "queued"
    pg_sessions.register("DEV_FIXTURE", "fixture-token", "fixture-gateway")
    ticket = pg_queue.claim("fixture-worker")
    assert pg_queue.preflight(ticket)
    rows = workflow_routes.history(20, 0, None, None, owner, planning_only=True)
    assert [(r["id"], r["phase"], r["status"], r["can_cancel"]) for r in rows] == [
        (identity, "planning", "queued", True)]
    pg_queue.save_plan(ticket, WorkflowPlan(steps=[{"action": "get_system_status"}]))
    detail = workflow_routes.detail(identity, owner)
    assert detail["phase"] == "running" and not detail["can_cancel"]


def prepare_dispatched():
    import pg_queue
    import pg_sessions
    from schemas import WorkflowPlan

    connection = pg_sessions.register("DEV_FIXTURE", "fixture-token", "gateway-a")
    assert connection is not None
    identity, _, _ = queue_request()
    ticket = pg_queue.claim("worker-a")
    assert pg_queue.preflight(ticket)
    plan = WorkflowPlan(steps=[{"action": "get_system_status"}, {"action": "get_system_status"}])
    pg_queue.save_plan(ticket, plan)
    dispatch = pg_queue.dispatch(ticket, 1, plan.steps[0].model_dump())
    return connection, ticket, dispatch


def test_cross_gateway_authority_duplicate_ack_and_lease_expiry(postgres):
    import database
    import pg_queue
    from models import Workflow, WorkflowStep

    seed()
    connection, ticket, dispatch = prepare_dispatched()
    assert pg_queue.ready_dispatches("gateway-b", 4) == []
    assert len(pg_queue.ready_dispatches("gateway-a", 4)) == 1
    with ThreadPoolExecutor(4) as pool:
        results = list(pool.map(lambda _: pg_queue.offer(connection, ticket.identity, dispatch), range(4)))
    assert results.count(True) == 1
    sent = []
    assert pg_queue.send_offered(connection, ticket.identity, dispatch, lambda envelope, _: sent.append(envelope))
    assert sent[0]["request_id"] == dispatch
    assert not pg_queue.send_offered(connection, ticket.identity, dispatch, lambda *_: pytest.fail("Duplicate"))
    assert pg_queue.receive_result(connection, dispatch, {"status": "success", "message": "private"})
    assert not pg_queue.receive_result(connection, dispatch, {"status": "success"})
    assert pg_queue.read_step(ticket, dispatch)["message"] == "private"
    second = pg_queue.dispatch(ticket, 2, {"action": "get_system_status"})
    assert pg_queue.offer(connection, ticket.identity, second)
    expire(ticket.identity)
    assert pg_queue.sweep() == 1
    assert not pg_queue.send_offered(connection, ticket.identity, second, lambda *_: pytest.fail("Stale send"))
    assert not pg_queue.receive_result(connection, second, {"status": "success"})
    assert pg_queue.claim("worker-b") is None
    with database.SessionLocal() as db:
        assert db.get(Workflow, ticket.identity).status == "outcome_unknown"
        rows = db.scalars(select(WorkflowStep).order_by(WorkflowStep.sequence)).all()
        assert [row.status for row in rows] == ["succeeded", "outcome_unknown"]


def test_revocation_and_shared_rate(postgres):
    import pg_queue
    import pg_rate
    import pg_sessions
    from device_routes import change_credential

    seed()
    connection, ticket, dispatch = prepare_dispatched()
    assert pg_queue.offer(connection, ticket.identity, dispatch)
    with ThreadPoolExecutor(2) as pool:
        token = pool.submit(change_credential, "DEV_FIXTURE", 17, False).result(timeout=5)
        assert not pool.submit(pg_queue.send_offered, connection, ticket.identity, dispatch,
                               lambda *_: pytest.fail("Rotated session sent")).result(timeout=5)
    assert pg_sessions.register("DEV_FIXTURE", "fixture-token", "other") is None
    replacement = pg_sessions.register("DEV_FIXTURE", token, "other")
    assert replacement.generation > connection.generation
    assert not pg_queue.receive_result(replacement, dispatch, {"status": "success"})
    assert pg_queue.read_step(ticket, dispatch)["status"] == "unknown"
    assert pg_queue.cancel(ticket.identity, 17) is False
    with ThreadPoolExecutor(8) as pool:
        waits = list(pool.map(lambda _: pg_rate.retry_after("auth", "fixture", 3), range(8)))
    assert waits.count(None) == 3
    assert all(1 <= value <= 60 for value in waits if value is not None)


def test_transport_failure_consumes_delivery_authority(postgres):
    import pg_queue

    seed()
    connection, ticket, dispatch = prepare_dispatched()
    assert pg_queue.offer(connection, ticket.identity, dispatch)
    attempts = []

    def uncertain_send(envelope, _):
        attempts.append(envelope["request_id"])
        raise TimeoutError()

    with pytest.raises(TimeoutError):
        pg_queue.send_offered(connection, ticket.identity, dispatch, uncertain_send)
    assert not pg_queue.send_offered(connection, ticket.identity, dispatch, uncertain_send)
    assert not pg_queue.receive_result(connection, dispatch, {"status": "success"})
    assert attempts == [dispatch]
    expire(ticket.identity)
    pg_queue.sweep()
    assert pg_queue.read_reply(ticket.identity)["body"]["workflow_status"] == "outcome_unknown"


def test_worker_gracefully_retires_heartbeat(postgres):
    import database
    import pg_queue
    import worker

    def heartbeat():
        with database.SessionLocal() as db:
            return pg_queue.heartbeat_active(db)

    async def exercise():
        stop = asyncio.Event()
        running = asyncio.create_task(worker.serve(stop, capacity=1, owner="graceful-fixture"))
        try:
            async with asyncio.timeout(8):
                while not await asyncio.to_thread(heartbeat):
                    await asyncio.sleep(.05)
        finally:
            stop.set()
            await asyncio.wait_for(running, timeout=4)
        assert not await asyncio.to_thread(heartbeat)

    asyncio.run(exercise())


def test_import_and_postgres_restore(postgres, tmp_path):
    import pg_schema
    from database import build_engine
    from migrations import migrate
    from models import User

    engine = postgres.engine
    source = tmp_path / "source.db"
    sqlite_engine = build_engine(f"sqlite:///{source}")
    migrate(sqlite_engine)
    sqlite_engine.dispose()
    with closing(sqlite3.connect(source)) as conn:
        conn.executescript("""
            INSERT INTO users(id, username, email, hashed_password, token_version)
              VALUES (42, 'imported', 'imported@example.com', 'synthetic', 'old-version');
            INSERT INTO devices(id, user_id, device_name, device_id, device_token, status)
              VALUES (23, 42, 'fixture', 'DEV_IMPORT', 'sha256:' || lower(hex(randomblob(32))), 'online');
            INSERT INTO workflows(id,user_id,device_id,operation,continue_on_error,status,created_at,updated_at)
              VALUES ('flow',42,'DEV_IMPORT','command',0,'running',datetime('now'),datetime('now'));
            INSERT INTO commands(id,user_id,device_id,command_data,status)
              VALUES (52,42,'DEV_IMPORT','{"action":"get_system_status"}','pending');
            INSERT INTO workflow_steps(id,workflow_id,sequence,action,status,request_id,log_id)
              VALUES (43,'flow',1,'get_system_status','dispatching','pending-marker',52);
            INSERT INTO memory_settings(user_id,enabled,retention_days) VALUES (42,1,30);
        """)
    assert pg_schema.import_sqlite(source, engine, dry_run=True)["users"] == 1
    with engine.connect() as conn:
        assert conn.scalar(text("SELECT count(*) FROM users")) == 0
    with pytest.raises(RuntimeError, match="maintenance"):
        pg_schema.import_sqlite(source, engine)
    assert pg_schema.import_sqlite(source, engine, maintenance_confirmed=True)["workflow_steps"] == 1
    with engine.begin() as conn:
        assert conn.scalar(text("SELECT status FROM workflows WHERE id='flow'")) == "outcome_unknown"
        assert conn.scalar(text("SELECT token_version FROM users WHERE id=42")) == "old-version"
        assert conn.scalar(text("SELECT enabled FROM memory_settings WHERE user_id=42")) is True
        assert conn.scalar(User.__table__.insert().values(username="new", email="new@example.com",
                           hashed_password="synthetic").returning(User.id)) == 43
    with pytest.raises(RuntimeError, match="empty"):
        pg_schema.import_sqlite(source, engine, maintenance_confirmed=True)
    pg_schema.reset_restored(engine)
    with engine.connect() as conn:
        assert conn.scalar(text("SELECT token_version FROM users WHERE id=42")) != "old-version"
        assert conn.scalar(text("SELECT enabled FROM memory_settings WHERE user_id=42")) is False
        assert conn.scalar(text("SELECT revoked_at IS NOT NULL FROM devices WHERE id=23"))
        assert conn.scalar(text("SELECT status FROM workflows WHERE id='flow'")) == "outcome_unknown"

@contextmanager
def stack(postgres, folder, replicas, *, separate=False):
    import socket
    import httpx

    folder.mkdir()
    env = {**os.environ, "DATABASE_URL": postgres.url, "QUEUE_ENCRYPTION_KEY": postgres.key,
           "DESKBUDDY_MODE": "development", "DESKBUDDY_ROLE": "all", "REGISTRATION_OPEN": "true",
           "ALLOWED_HOSTS": "", "TRUSTED_PROXY_IPS": "", "DESKBUDDY_BIND_HOST": "127.0.0.1",
           "API_RATE": "10000", "AUTH_RATE": "100", "USER_RATE": "10000",
           "COMMAND_RATE": "1000", "DEVICE_RATE": "1000", "WORKFLOW_HTTP_WAIT": "15",
           "WORKER_CONCURRENCY": "4", "LOG_LEVEL": "INFO"}
    ports = []
    for _ in range(replicas * (2 if separate else 1)):
        with socket.socket() as reserved:
            reserved.bind(("127.0.0.1", 0))
            ports.append(reserved.getsockname()[1])
    processes = []
    files = []
    try:
        for index in range(replicas):
            children = [
                ("api", ["-m", "serve"], ports[index], "api" if separate else "all"),
                ("worker", ["-c", "import asyncio\nfrom inference_service import inference\n"
                            "from schemas import WorkflowPlan\n"
                            "async def mock_plan(_): return WorkflowPlan(steps=[{'action':'get_system_status'}])\n"
                            "inference.plan = mock_plan\nfrom worker import main\nasyncio.run(main())"],
                 ports[index], "all"),
            ]
            if separate:
                children.append(("gateway", ["-m", "serve"], ports[index + replicas], "gateway"))
            for kind, command, port, role in children:
                child = {**env, "DESKBUDDY_PORT": str(port), "DESKBUDDY_ROLE": role}
                output = (folder / f"{kind}-{index}.log").open("wb")
                files.append(output)
                processes.append(subprocess.Popen([sys.executable, *command], env=child,
                    cwd=Path(__file__).resolve().parents[1], stdout=output, stderr=output,
                    creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0)))
        bases = [f"http://127.0.0.1:{port}" for port in ports]
        deadline = time.monotonic() + 12
        with httpx.Client(timeout=2, trust_env=False) as probe:
            for base in bases:
                while time.monotonic() < deadline:
                    try:
                        if probe.get(base + "/health/ready").status_code == 200:
                            break
                    except httpx.TransportError:
                        pass
                    if any(item.poll() is not None for item in processes):
                        pytest.fail("A test replica exited during startup")
                    time.sleep(0.15)
                else:
                    pytest.fail("Test replicas failed to become ready")
        yield bases
    finally:
        for child in processes:
            if child.poll() is None:
                child.terminate()
        for child in processes:
            try:
                child.wait(timeout=4)
            except subprocess.TimeoutExpired:
                child.kill()
                child.wait(timeout=2)
        for output in files:
            output.close()


def register_account(client, base, name):
    account = {"username": name, "password": "synthetic-fixture-password"}
    assert client.post(base + "/auth/register", json={**account, "email": f"{name}@example.com"}).status_code == 201
    token = client.post(base + "/auth/login", data=account).json()["access_token"]
    return {"Authorization": f"Bearer {token}"}


def enroll_agent(client, base, identity, name):
    response = client.post(base + "/devices/register", headers=identity, json={"device_name": name})
    assert response.status_code == 201
    device = response.json()
    return device["device_id"], {"Authorization": "Bearer " + device["device_token"]}


def agent_url(base, device):
    return base.replace("http://", "ws://") + "/ws/agent/" + device


def test_separate_processes_route_and_revoke(postgres, tmp_path):
    import httpx
    import json
    from websockets.exceptions import ConnectionClosedError, InvalidStatus
    from websockets.sync.client import connect

    with stack(postgres, tmp_path / "replicas", 2, separate=True) as bases, httpx.Client(timeout=8, trust_env=False) as client:
        api, second_api, _, gateway = bases
        owner = register_account(client, api, "cross-instance")
        device, agent = enroll_agent(client, api, owner, "Simulated device")
        address = agent_url(gateway, device)
        headers = {**owner, "Idempotency-Key": "cross-instance-key"}
        payload = {"device_id": device, "text": "private mocked request"}
        with connect(address, additional_headers=agent, proxy=None) as socket, ThreadPoolExecutor(2) as pool:
            sync = pool.submit(client.post, api + "/command/natural", headers=headers, json=payload)
            envelope = json.loads(socket.recv(timeout=6))
            assert envelope["action"] == "get_system_status"
            duplicate = client.post(second_api + "/command/natural", headers=headers, json=payload)
            assert duplicate.status_code == 200 and duplicate.json()["workflow_status"] == "running"
            socket.send(json.dumps({"request_id": envelope["request_id"], "status": "success",
                                    "data": "private-original-result"}))
            result = sync.result(timeout=8)
            assert result.status_code == 200 and result.json()["workflow_status"] == "succeeded"
            assert result.json()["steps"][0]["result"]["data"] == "private-original-result"
            assert result.json()["workflow_id"] == duplicate.json()["workflow_id"]
            assert "private" not in client.get(api + "/workflows/" + result.json()["workflow_id"], headers=owner).text
            other_job = client.post(api + "/command/natural", headers={**owner, "Prefer": "respond-async"}, json=payload)
            assert other_job.status_code == 202 and other_job.headers["Preference-Applied"] == "respond-async"
            socket.recv(timeout=6)
            assert client.delete(api + "/devices/" + device, headers=owner).status_code == 204
            with pytest.raises(ConnectionClosedError):
                socket.recv(timeout=5)
            for _ in range(40):
                status = client.get(api + other_job.headers["Location"], headers=owner).json()["status"]
                if status == "outcome_unknown":
                    break
                time.sleep(.05)
            assert status == "outcome_unknown"
            feed = client.get(second_api + "/notifications", headers=owner)
            feed.raise_for_status()
            categories = {row["category"] for row in feed.json()["items"]}
            assert {"credential.enrolled", "device.online", "workflow.succeeded",
                    "credential.revoked", "device.offline", "workflow.outcome_unknown"} <= categories
            assert "private" not in feed.text
        with pytest.raises(InvalidStatus):
            with connect(address, additional_headers=agent, proxy=None):
                pytest.fail("Revoked credential reconnected across instances")
        assert client.post(api + "/auth/logout", headers=owner).status_code == 204
        assert client.get(second_api + "/devices", headers=owner).status_code == 401

        # Stop connections to this test database only. Every replica must fail
        # closed and recover through its connection pool when access returns.
        admin_url = make_url(os.environ["DESKBUDDY_TEST_POSTGRES_URL"]).set(drivername="postgresql+psycopg")
        admin = create_engine(admin_url, isolation_level="AUTOCOMMIT", hide_parameters=True)
        name = postgres.engine.url.database
        with admin.connect() as control:
            try:
                control.execute(text(f"ALTER DATABASE {name} ALLOW_CONNECTIONS false"))
                control.execute(text("SELECT pg_terminate_backend(pid) FROM pg_stat_activity WHERE datname=:name"),
                                {"name": name})
                assert client.get(gateway + "/health/live").status_code == 200
                assert client.get(api + "/health/ready").status_code == 503
                assert client.get(second_api + "/devices", headers=owner).status_code == 503
            finally:
                control.execute(text(f"ALTER DATABASE {name} ALLOW_CONNECTIONS true"))
        admin.dispose()
        for _ in range(50):
            if client.get(api + "/health/ready").status_code == 200:
                break
            time.sleep(.1)
        else:
            pytest.fail("API did not recover after database connectivity returned")


@pytest.mark.skipif(not os.getenv("DESKBUDDY_BENCHMARK"), reason="Opt-in performance run")
@pytest.mark.parametrize("replicas", [1, 2])
def test_benchmark(postgres, tmp_path, replicas, capsys):
    import json
    import statistics
    from threading import Event
    import httpx
    from websockets.sync.client import connect

    count = int(os.getenv("DESKBUDDY_BENCHMARK_REQUESTS", "32"))
    devices = 4
    folder = tmp_path / "benchmark"
    with stack(postgres, folder, replicas) as bases, httpx.Client(timeout=15, trust_env=False) as client:
        owner = register_account(client, bases[0], "benchmark")
        agents = [enroll_agent(client, bases[0], owner, f"benchmark-{index}") for index in range(devices)]
        stop = Event()
        ready = [Event() for _ in range(devices)]

        def simulate(index):
            device, headers = agents[index]
            with connect(agent_url(bases[index % replicas], device), additional_headers=headers, proxy=None) as ws:
                ready[index].set()
                while not stop.is_set():
                    try:
                        command = json.loads(ws.recv(timeout=.2))
                    except TimeoutError:
                        continue
                    ws.send(json.dumps({"request_id": command["request_id"], "status": "success"}))

        def submit(index):
            payload = {"device_id": agents[index % devices][0], "command": {"action": "get_system_status"}}
            start = time.monotonic()
            try:
                reply = client.post(bases[index % replicas] + "/command", headers=owner, json=payload)
                success = reply.status_code == 200 and reply.json()["workflow_status"] == "succeeded"
            except httpx.HTTPError:
                success = False
            return (time.monotonic() - start) * 1000, success

        with ThreadPoolExecutor(devices) as sockets:
            tasks = [sockets.submit(simulate, index) for index in range(devices)]
            try:
                assert all(event.wait(4) for event in ready)
                # Probe agents before the timed run has a chance to race the upgrade.
                for _ in range(30):
                    if all(device["status"] == "online" for device in
                           client.get(bases[0] + "/devices", headers=owner).json()["items"]):
                        break
                    time.sleep(.05)
                started = time.monotonic()
                with ThreadPoolExecutor(8) as load:
                    results = list(load.map(submit, range(count)))
                duration = time.monotonic() - started
                with postgres.engine.connect() as connection:
                    sessions = connection.scalar(text(
                        "SELECT count(*) FROM pg_stat_activity WHERE datname = current_database()"))
            finally:
                stop.set()
            for task in tasks:
                task.result(timeout=4)
    timings = [result[0] for result in results]
    p = statistics.quantiles(timings, n=100, method="inclusive")
    waits = []
    for logfile in folder.glob("worker-*.log"):
        for line in logfile.read_text(encoding="utf-8").splitlines():
            try:
                event = json.loads(line)
            except ValueError:
                continue
            if event.get("event") == "workflow_claimed":
                waits.append(event["queue_wait_ms"])
    succeeded = sum(result[1] for result in results)
    with capsys.disabled():
        print(json.dumps({"replicas_per_role": replicas, "requests": count, "devices": devices,
            "request_concurrency": 8, "duration_seconds": round(duration, 3),
            "requests_per_second": round(count / duration, 2),
            "workflows_per_second": round(succeeded / duration, 2),
            "median_ms": round(statistics.median(timings), 1), "p95_ms": round(p[94], 1),
            "p99_ms": round(p[98], 1), "median_queue_wait_ms": statistics.median(waits) if waits else None,
            "postgres_sessions_after_load": sessions, "errors": count - succeeded}))
    assert succeeded == count

def test_native_backup_restore_fences_pending_dispatch(postgres, tmp_path):
    import re
    import shutil
    import pg_queue
    import pg_schema

    pg_dump, pg_restore = shutil.which("pg_dump"), shutil.which("pg_restore")
    if not pg_dump or not pg_restore:
        pytest.skip("PostgreSQL backup utilities are unavailable")
    version = subprocess.run([pg_dump, "--version"], check=True, capture_output=True, text=True).stdout
    major = int(re.search(r"(\d+)\.", version)[1])
    with postgres.engine.connect() as connection:
        server = int(connection.scalar(text("SHOW server_version_num"))) // 10000
    if major < server:
        pytest.skip("pg_dump is older than the disposable server")

    import database
    seed()
    route, ticket, dispatch = prepare_dispatched()
    assert pg_queue.offer(route, ticket.identity, dispatch)
    url = make_url(postgres.url)
    harness = make_url(os.environ["DESKBUDDY_TEST_POSTGRES_URL"]).set(drivername="postgresql+psycopg")
    admin = create_engine(harness, isolation_level="AUTOCOMMIT", hide_parameters=True)
    destination = f"deskbuddy_test_restore_{uuid4().hex}"
    with admin.connect() as control:
        control.execute(text(f"CREATE DATABASE {destination}"))
    restored = database.build_engine(url.set(database=destination))
    archive = tmp_path / "deskbuddy.dump"
    child = {**os.environ, "PGHOST": url.host, "PGPORT": str(url.port or 5432),
             "PGUSER": url.username, "PGPASSWORD": url.password or "", "PGDATABASE": url.database}
    try:
        options = [f"--exclude-table-data={model.__tablename__}" for model in pg_schema.COORDINATION]
        dump = subprocess.run([pg_dump, "-w", "-Fc", "-f", str(archive), *options],
                              env=child, capture_output=True, timeout=8)
        assert dump.returncode == 0 and archive.stat().st_size > 0
        listing = subprocess.run([pg_restore, "--list", str(archive)], capture_output=True, timeout=5)
        assert listing.returncode == 0 and b"TABLE DATA public workflow_steps" in listing.stdout
        target = {**child, "PGDATABASE": destination}
        recovery = subprocess.run([pg_restore, "-w", "--exit-on-error", "--single-transaction",
                                   "--no-owner", "--no-privileges", "-d", destination, str(archive)],
                                  env=target, capture_output=True, timeout=8)
        assert recovery.returncode == 0
        pg_schema.reset_restored(restored)
        with restored.connect() as connection:
            assert connection.scalar(text("SELECT status FROM workflows")) == "outcome_unknown"
            assert connection.scalar(text("SELECT revoked_at IS NOT NULL FROM devices"))
            assert connection.scalar(text("SELECT token_version <> '' FROM users"))
            assert connection.scalar(text("SELECT count(*) FROM deskbuddy_jobs")) == 0
            assert connection.scalar(text("SELECT count(*) FROM deskbuddy_device_routes")) == 0
    finally:
        restored.dispose()
        with admin.connect() as control:
            control.execute(text(f"DROP DATABASE {destination} WITH (FORCE)"))
        admin.dispose()
