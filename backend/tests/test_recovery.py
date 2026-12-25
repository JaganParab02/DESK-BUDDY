"""Simulated restart boundaries against a disposable copy of a v2.1 database."""
import asyncio
import shutil
from concurrent.futures import ThreadPoolExecutor
from threading import Barrier

import pytest


def test_notification_upgrade_from_v30_is_repeatable(tmp_path):
    from sqlalchemy import create_engine, text
    from migrations import migrate
    from assistant_models import Alert, MutedGroup
    from db_backup import inspect as inspect_backup, read_only
    path = tmp_path / "upgrade.db"
    engine = create_engine(f"sqlite:///{path}")
    try:
        migrate(engine)
        with engine.begin() as connection:
            Alert.__table__.drop(connection)
            MutedGroup.__table__.drop(connection)
            connection.execute(text("DELETE FROM assistant_migrations WHERE version=43"))
        with read_only(path) as source:
            assert inspect_backup(source) == 23
        migrate(engine)
        migrate(engine)
        with engine.connect() as connection:
            assert connection.scalars(text("SELECT version FROM assistant_migrations ORDER BY version")).all() == [30, 43]
    finally:
        engine.dispose()


@pytest.fixture
def database_copy(tmp_path, monkeypatch):
    from sqlalchemy import create_engine, event
    from sqlalchemy.orm import sessionmaker
    monkeypatch.setenv("JWT_SECRET_KEY", "test-only-not-a-production-secret-1234567890")
    monkeypatch.setenv("DATABASE_URL", f"sqlite:///{tmp_path / 'bootstrap.db'}")
    import main
    import workflow_store as store
    from models import User, Device, CommandLog
    from device_credentials import verify_device_token

    legacy = tmp_path / "legacy.db"
    engine = create_engine(f"sqlite:///{legacy}")
    with engine.begin() as conn:
        for table in (User.__table__, Device.__table__, CommandLog.__table__):
            table.create(conn)
        conn.execute(User.__table__.insert().values(id=1, email="test@example.com",
                                                     username="owner", hashed_password="test"))
        conn.execute(Device.__table__.insert().values(user_id=1, device_id="DEV_TEST", device_name="Test desktop",
                                                       device_token="legacy-test-token", status="online"))
    engine.dispose()
    copy = tmp_path / "copy.db"
    shutil.copyfile(legacy, copy)
    engine = create_engine(f"sqlite:///{copy}")
    @event.listens_for(engine, "connect")
    def enable_fk(conn, _):
        conn.execute("PRAGMA foreign_keys=ON")
    factory = sessionmaker(bind=engine)
    monkeypatch.setattr(main, "engine", engine)
    monkeypatch.setattr(main, "SessionLocal", factory)
    monkeypatch.setattr(store, "SessionLocal", factory)
    main.startup()
    with factory() as db:
        device = db.query(Device).one()
        assert device.status == "offline"
        assert verify_device_token("legacy-test-token", device.device_token)
        assert device.device_token != "legacy-test-token"
    yield factory
    engine.dispose()


def request():
    from schemas import APICommandRequest
    return APICommandRequest(device_id="DEV_TEST", command={"action": "get_system_status"})


@pytest.mark.parametrize("boundary,status,expected", [
    ("reservation", "interrupted", []),
    ("plan", "interrupted", ["skipped", "skipped"]),
    ("marker", "outcome_unknown", ["outcome_unknown", "skipped"]),
    ("delivery", "outcome_unknown", ["outcome_unknown", "skipped"]),
    ("between", "interrupted", ["succeeded", "skipped"]),
    ("terminal", "succeeded", ["succeeded", "succeeded"]),
])
def test_repeated_restart(database_copy, boundary, status, expected):
    import main
    import workflow_store as store
    from models import Workflow
    from schemas import WorkflowPlan
    from websocket_manager import ConnectionManager

    payload = request()
    identity, _, _ = store.reserve(1, "command", payload, "test-key")
    if boundary != "reservation":
        store.save_plan(identity, WorkflowPlan(steps=[payload.command, payload.command]))
    if boundary not in {"reservation", "plan"}:
        marker = store.dispatch(identity, 1)
        if boundary == "delivery":
            manager = ConnectionManager()
            class Socket:
                async def send_json(self, envelope):
                    assert envelope["request_id"] == marker
                    manager.receive_response(payload.device_id, self, {"request_id": marker, "status": "success"})
            socket = Socket()
            manager.active_connections[payload.device_id] = socket
            result = asyncio.run(manager.send_command_and_wait(payload.device_id, payload.command.model_dump(),
                                                               request_id=marker, expected_session=socket))
            assert result["status"] == "success"
        if boundary in {"between", "terminal"}:
            store.finish(identity, 1, marker, "success")
            with pytest.raises(RuntimeError):
                store.finish(identity, 1, marker, "success")
        if boundary == "terminal":
            store.finish(identity, 2, store.dispatch(identity, 2), "success")
    snapshots = []
    for _ in range(2):
        main.startup()
        with database_copy() as db:
            flow = db.get(Workflow, identity)
            assert flow.status == status
            rows = store.steps(db, identity)
            assert [s.status for s in rows] == expected
            snapshots.append((flow.finished_at, [(s.request_id, s.finished_at) for s in rows]))
        assert store.reserve(1, "command", payload, "test-key") == (identity, status, False)
    assert snapshots[0] == snapshots[1]


def test_racing_reservations_and_retention(database_copy):
    import workflow_store as store
    from models import Workflow
    barrier = Barrier(4)
    def submit(_):
        barrier.wait(timeout=5)
        return store.reserve(1, "command", request(), "test-key")
    with ThreadPoolExecutor(4) as pool:
        results = list(pool.map(submit, range(4)))
    assert len({r[0] for r in results}) == 1
    assert sum(r[2] for r in results) == 1
    identity = results[0][0]
    store.abort(identity, "test_failure")
    with database_copy.begin() as db:
        db.get(Workflow, identity).finished_at = store.now() - store.RETENTION
    replacement, _, fresh = store.reserve(1, "command", request(), "test-key")
    assert fresh and replacement != identity


def test_agent_requires_local_approval(monkeypatch):
    import importlib.util
    import json
    import sys
    import time
    from pathlib import Path
    from types import SimpleNamespace

    directory = Path(__file__).resolve().parents[2] / "desktop_agent"
    monkeypatch.syspath_prepend(str(directory))
    called = []
    def fake_command(command):
        called.append(command)
        return {"status": "success"}
    monkeypatch.setitem(sys.modules, "command_handler", SimpleNamespace(handle_command=fake_command))
    spec = importlib.util.spec_from_file_location("simulated_agent", directory / "websocket_client.py")
    agent = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(agent)
    responses = []
    class Socket:
        state = agent.State.OPEN
        async def send(self, data):
            responses.append(json.loads(data))
    envelope = {"request_id": "simulated", "action": "get_system_status", "expires_at": time.time()+30}
    for answer in ("n", "y"):
        monkeypatch.setattr("builtins.input", lambda prompt: answer)
        asyncio.run(agent._respond(Socket(), envelope))
    closed = Socket()
    def approve_after_close(prompt):
        closed.state = agent.State.CLOSED
        return "y"
    monkeypatch.setattr("builtins.input", approve_after_close)
    asyncio.run(agent._respond(closed, envelope))
    assert [r["status"] for r in responses] == ["denied", "success"]
    assert called == [{"action": "get_system_status"}]



def test_dispatch_invariants(database_copy):
    import workflow_store as store
    from schemas import WorkflowPlan
    payload = request()
    identity, _, _ = store.reserve(1, "command", payload, None)
    plan = WorkflowPlan(steps=[payload.command, payload.command])
    store.save_plan(identity, plan)
    for invalid in (0, 2, 3):
        with pytest.raises(RuntimeError):
            store.dispatch(identity, invalid)
    marker = store.dispatch(identity, 1)
    with pytest.raises(RuntimeError):
        store.dispatch(identity, 1)
    with pytest.raises(RuntimeError):
        store.finish(identity, 1, "wrong-marker", "success")
    assert store.finish(identity, 1, marker, "denied") == "denied"
    with pytest.raises(RuntimeError):
        store.dispatch(identity, 2)
