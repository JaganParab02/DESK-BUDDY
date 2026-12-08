"""Run SQLite migration and recovery drills against synthetic databases."""
import json
import sqlite3
from contextlib import closing
from pathlib import Path

import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from test_recovery import database_copy


def database_path(factory):
    with factory() as session:
        return Path(session.get_bind().url.database)


def test_backup_wal_integrity_retention_and_restore(database_copy, tmp_path, monkeypatch):
    import main
    import workflow_store as store
    from db_backup import backup, restore, verify
    from models import Device, User, Workflow
    from schemas import APICommandRequest, WorkflowPlan

    payload = APICommandRequest(device_id="DEV_TEST", command={"action": "get_system_status"})
    identity, _, _ = store.reserve(1, "command", payload, "backup-test")
    store.save_plan(identity, WorkflowPlan(steps=[payload.command, payload.command]))
    store.dispatch(identity, 1)
    source = database_path(database_copy)
    directory = tmp_path / "backups"
    directory.mkdir()
    unrelated = directory / "keep-me.txt"
    unrelated.touch()
    with closing(sqlite3.connect(source)) as live:
        assert live.execute("PRAGMA journal_mode=WAL").fetchone() == ("wal",)
        live.execute("UPDATE users SET token_version = 'wal-version' WHERE id = 1")
        live.commit()
        first = backup(source, directory, keep=1)
        assert verify(first) == 23
        with closing(sqlite3.connect(first)) as copy:
            assert copy.execute("SELECT token_version FROM users").fetchone() == ("wal-version",)
        snapshot = backup(source, directory, keep=1)
        assert not first.exists() and unrelated.exists()
    with pytest.raises(FileExistsError):
        restore(snapshot, source)
    recovered = tmp_path / "restored.db"
    restore(snapshot, recovered)
    assert verify(recovered) == 23
    assert verify(snapshot) == 23
    with database_copy() as original:
        assert original.get(User, 1).token_version == "wal-version"
        assert original.query(Device).one().revoked_at is None
        assert original.get(Workflow, identity).status == "running"

    engine = create_engine(f"sqlite:///{recovered}")
    factory = sessionmaker(bind=engine)
    monkeypatch.setattr(main, "engine", engine)
    monkeypatch.setattr(main, "SessionLocal", factory)
    monkeypatch.setattr(store, "SessionLocal", factory)
    main.startup()
    with factory() as db:
        assert db.get(User, 1).token_version != "wal-version"
        device = db.query(Device).one()
        assert device.revoked_at is not None and device.status == "offline"
        assert db.get(Workflow, identity).status == "outcome_unknown"
        assert [step.status for step in store.steps(db, identity)] == ["outcome_unknown", "skipped"]
    assert store.reserve(1, "command", payload, "backup-test") == (identity, "outcome_unknown", False)
    engine.dispose()


def test_backup_rejects_corruption_and_unsupported_version(database_copy, tmp_path):
    from db_backup import restore, verify
    from migrations import migrate

    corrupt = tmp_path / "corrupt.db"
    corrupt.write_bytes(b"not SQLite")
    target = tmp_path / "new.db"
    with pytest.raises(sqlite3.DatabaseError):
        restore(corrupt, target)
    assert not target.exists()
    assert not list(tmp_path.glob(".deskbuddy-*.tmp"))
    source = database_path(database_copy)
    with closing(sqlite3.connect(source)) as db:
        db.execute("INSERT INTO deskbuddy_migrations VALUES (24)")
        db.commit()
    with pytest.raises(ValueError, match="migration"):
        verify(source)
    with closing(sqlite3.connect(source)) as db:
        db.execute("DELETE FROM deskbuddy_migrations WHERE version = 24")
        db.execute("DROP TABLE workflow_steps")
        db.commit()
    with pytest.raises(RuntimeError, match="Missing DeskBuddy tables"):
        migrate(database_copy.kw["bind"])


def test_migrate_real_22_schema_redacts_legacy_audit(database_copy, tmp_path):
    from db_backup import backup, restore, verify
    from migrations import migrate

    source = database_path(database_copy)
    with closing(sqlite3.connect(source)) as db:
        db.execute("DELETE FROM deskbuddy_migrations WHERE version = 23")
        db.execute("ALTER TABLE users DROP COLUMN token_version")
        db.execute("ALTER TABLE devices DROP COLUMN revoked_at")
        db.execute("""INSERT INTO commands(user_id, device_id, command_data, response_data, status)
                      VALUES (1, 'DEV_TEST', ?, ?, 'success')""",
                   (json.dumps({"action": "search_file", "query": "old-private-query"}),
                    json.dumps({"results": ["old-private-result"]})))
        db.commit()
    assert verify(source) == 22
    old_backup = backup(source, tmp_path / "legacy")
    restored = tmp_path / "upgraded.db"
    restore(old_backup, restored)
    assert verify(restored) == 23
    assert verify(old_backup) == 22
    rollback = tmp_path / "rollback.db"
    restore(old_backup, rollback, rollback_v22=True)
    assert verify(rollback) == 22
    with closing(sqlite3.connect(rollback)) as db:
        from device_credentials import verify_device_token
        digest, = db.execute("SELECT device_token FROM devices").fetchone()
        assert digest.startswith("sha256:")
        assert not verify_device_token("legacy-test-token", digest)
    migrate(database_copy.kw["bind"])
    migrate(database_copy.kw["bind"])
    with closing(sqlite3.connect(source)) as db:
        assert db.execute("SELECT version FROM deskbuddy_migrations ORDER BY version").fetchall() == [(22,), (23,)]
        assert db.execute("SELECT token_version FROM users").fetchone() == ("",)
        assert db.execute("SELECT revoked_at FROM devices").fetchone() == (None,)
        command, result = db.execute("SELECT command_data, response_data FROM commands").fetchone()
        assert json.loads(command) == {"action": "search_file"}
        assert json.loads(result) == {"status": "success"}
