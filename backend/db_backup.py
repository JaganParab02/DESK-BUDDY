"""Consistent SQLite snapshots and recovery to a new, private file."""
import argparse
import os
import re
import sqlite3
import tempfile
import time
from contextlib import closing, contextmanager
from datetime import datetime, timezone
from pathlib import Path
from uuid import uuid4

from sqlalchemy import create_engine
from sqlalchemy.engine import URL
from sqlalchemy.exc import SQLAlchemyError

from migrations import REDACT_COMMAND_AUDIT, SCHEMA_VERSION, migrate

BACKUP_NAME = re.compile(r"deskbuddy-\d{8}T\d{12}Z-[a-f0-9]{8}\.db")
TABLE_FIELDS = {
    "users": {"id", "email", "username", "hashed_password"},
    "devices": {"id", "user_id", "device_id", "device_token"},
    "commands": {"id", "user_id", "device_id", "command_data", "response_data", "status"},
    "workflows": {"id", "user_id", "device_id", "status"},
    "workflow_steps": {"workflow_id", "status", "request_id"},
}


def inspect(connection):
    if connection.execute("PRAGMA integrity_check").fetchall() != [("ok",)]:
        raise ValueError("SQLite integrity check failed")
    if connection.execute("PRAGMA foreign_key_check").fetchone() is not None:
        raise ValueError("SQLite foreign key check failed")
    for table, fields in TABLE_FIELDS.items():
        if not fields <= {row[1] for row in connection.execute(f"PRAGMA table_info({table})")}:
            raise ValueError("Database is missing expected DeskBuddy columns")
    ledger = [row[0] for row in connection.execute("SELECT version FROM deskbuddy_migrations ORDER BY version")]
    from assistant_models import ASSISTANT_TABLES, V30_TABLES
    tables = {row[0] for row in connection.execute("SELECT name FROM sqlite_master WHERE type='table'")}
    if "assistant_migrations" in tables or any(m.__tablename__ in tables for m in ASSISTANT_TABLES):
        versions = connection.execute("SELECT version FROM assistant_migrations ORDER BY version").fetchall() if "assistant_migrations" in tables else []
        if versions not in ([(30,)], [(30,), (43,)]):
            raise ValueError("Unsupported assistant migration history")
        expected = V30_TABLES if versions == [(30,)] else ASSISTANT_TABLES
        if any(m not in expected and m.__tablename__ in tables for m in ASSISTANT_TABLES):
            raise ValueError("Unversioned assistant tables")
        for model in expected:
            table = model.__table__
            if not {c.name for c in table.columns} <= {
                    row[1] for row in connection.execute(f"PRAGMA table_info({table.name})")}:
                raise ValueError("Incomplete assistant backup")
    if ledger not in ([22], [22, SCHEMA_VERSION]):
        raise ValueError("Unsupported DeskBuddy migration history")
    if ledger[-1] == SCHEMA_VERSION:
        for table, column in (("users", "token_version"), ("devices", "revoked_at")):
            if column not in {row[1] for row in connection.execute(f"PRAGMA table_info({table})")}:
                raise ValueError("Database is missing credential lifecycle columns")
    return ledger[-1]


def read_only(path):
    return closing(sqlite3.connect(path.resolve(strict=True).as_uri() + "?mode=ro", uri=True, timeout=5))


def verify(path):
    with read_only(path) as db:
        return inspect(db)


@contextmanager
def staged_file(directory):
    handle, name = tempfile.mkstemp(dir=directory, prefix=".deskbuddy-", suffix=".tmp")
    os.close(handle)
    stage = Path(name)
    try:
        yield stage
    finally:
        stage.unlink(missing_ok=True)


def snapshot(source, stage):
    deadline = time.monotonic() + 120

    def progress(_status, _remaining, _total):
        if time.monotonic() > deadline:
            raise TimeoutError("SQLite snapshot timed out")

    with read_only(source) as original, closing(sqlite3.connect(stage)) as copy:
        original.backup(copy, pages=256, progress=progress, sleep=0.05)
        copy.execute("PRAGMA journal_mode=DELETE")
        inspect(copy)


def publish(stage, target):
    # Exclusive publication of a completed file on the same filesystem.
    with stage.open("r+b") as data:
        os.fsync(data.fileno())
    os.link(stage, target)
    if hasattr(os, "O_DIRECTORY"):
        directory = os.open(target.parent, os.O_RDONLY | os.O_DIRECTORY)
        try:
            os.fsync(directory)
        finally:
            os.close(directory)


def backup(source, destination, keep=7):
    if keep < 1:
        raise ValueError("Retention must keep at least one backup")
    destination.mkdir(mode=0o700, parents=True, exist_ok=True)
    timestamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%S%fZ")
    target = destination / f"deskbuddy-{timestamp}-{uuid4().hex[:8]}.db"
    with staged_file(destination) as stage:
        snapshot(source, stage)
        publish(stage, target)
    files = sorted((path for path in destination.iterdir()
                    if BACKUP_NAME.fullmatch(path.name) and path.is_file() and not path.is_symlink()),
                   reverse=True)
    for old in files[keep:]:
        if old.resolve() != source.resolve():
            old.unlink(missing_ok=True)
    return target


def restore(source, target, *, rollback_v22=False):
    if target.exists() or target.is_symlink():
        raise FileExistsError("Restore destination already exists")
    with staged_file(target.parent) as stage:
        snapshot(source, stage)
        version = verify(stage)
        if rollback_v22 and version != 22:
            raise ValueError("v2.2 rollback requires a verified schema 22 backup")
        if not rollback_v22:
            engine = create_engine(URL.create("sqlite", database=str(stage)))
            try:
                migrate(engine)
            finally:
                engine.dispose()
        # A snapshot predates some revocations. Invalidate every saved credential
        # so restoring old state cannot silently grant access again.
        with closing(sqlite3.connect(stage)) as db:
            db.execute("PRAGMA secure_delete=ON")
            with db:
                db.execute("""UPDATE devices SET device_token = 'sha256:' || lower(hex(randomblob(32))),
                              status = 'offline'""")
                if rollback_v22:
                    db.execute(REDACT_COMMAND_AUDIT)
                else:
                    db.execute("UPDATE users SET token_version = lower(hex(randomblob(16)))")
                    db.execute("UPDATE devices SET revoked_at = coalesce(revoked_at, datetime('now'))")
                    db.execute("UPDATE memory_settings SET enabled = 0")
                    db.execute("UPDATE assistant_schedules SET state = 'paused' WHERE state = 'active'")
            inspect(db)
        publish(stage, target)


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    commands = cli.add_subparsers(dest="operation", required=True)
    create = commands.add_parser("backup")
    create.add_argument("source", type=Path)
    create.add_argument("directory", type=Path)
    create.add_argument("--keep", type=int, default=7)
    check = commands.add_parser("verify")
    check.add_argument("source", type=Path)
    recovery = commands.add_parser("restore")
    recovery.add_argument("source", type=Path)
    recovery.add_argument("new_database", type=Path)
    recovery.add_argument("--rollback-v22", action="store_true",
                          help="retain schema 22 and require a new JWT signing key before starting v2.2")
    args = cli.parse_args()
    try:
        if args.operation == "backup":
            print(backup(args.source, args.directory, args.keep).name)
        elif args.operation == "verify":
            print(f"Verified DeskBuddy schema {verify(args.source)}")
        else:
            restore(args.source, args.new_database, rollback_v22=args.rollback_v22)
            print("Restored to a new file. Sign in again and re-enroll devices.")
            if args.rollback_v22:
                print("Generate a new JWT signing key before starting v2.2.")
    except (OSError, ValueError, RuntimeError, sqlite3.Error, SQLAlchemyError) as error:
        cli.exit(1, f"Database operation failed ({type(error).__name__}). Check paths, permissions and schema.\n")


if __name__ == "__main__":
    main()
