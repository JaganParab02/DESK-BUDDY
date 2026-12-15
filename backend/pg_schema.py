"""Controlled PostgreSQL schema and offline recovery commands."""
import argparse
import os
import re
import sqlite3
import uuid
from assistant_models import ASSISTANT_TABLES, migrate_assistant, validate_assistant
from contextlib import closing
from datetime import datetime
from pathlib import Path

from sqlalchemy import func, inspect, select, text
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

from coordination_models import DeviceRoute, Job, Quota, WorkerHeartbeat
from database import Base, db_now, distributed, engine, transaction_lock
from device_credentials import PREFIX, create_device_token, hash_device_token
from models import CommandLog, Device, User, Workflow, WorkflowStep
from workflow_store import ACTIVE, reconcile_one

VERSION = 24
LOCK_NAMESPACE = 24401
CORE = (User, Device, CommandLog, Workflow, WorkflowStep)
COORDINATION = (DeviceRoute, Job, Quota, WorkerHeartbeat)


def validate(connection):
    if connection.scalars(text("SELECT version FROM deskbuddy_migrations ORDER BY version")).all() != [VERSION]:
        raise RuntimeError("PostgreSQL schema requires an explicit v2.4 migration")
    available = inspect(connection)
    validate_assistant(connection)
    for model in CORE + COORDINATION:
        expected = {column.name for column in model.__table__.columns}
        if not available.has_table(model.__tablename__) or not expected <= {
            column["name"] for column in available.get_columns(model.__tablename__)
        }:
            raise RuntimeError("PostgreSQL schema is missing required tables or columns")


def migrate(database=engine):
    if not distributed(database):
        raise RuntimeError("The PostgreSQL migration command requires a PostgreSQL DATABASE_URL")
    with database.begin() as connection:
        transaction_lock(connection, LOCK_NAMESPACE)
        connection.execute(text("SET LOCAL statement_timeout = 0"))
        connection.execute(text("CREATE TABLE IF NOT EXISTS deskbuddy_migrations (version INTEGER PRIMARY KEY)"))
        versions = connection.scalars(text("SELECT version FROM deskbuddy_migrations")).all()
        if not versions:
            if any(inspect(connection).has_table(model.__tablename__) for model in CORE + COORDINATION):
                raise RuntimeError("Unversioned existing tables require operator review")
            Base.metadata.create_all(connection, tables=[model.__table__ for model in CORE + COORDINATION])
            connection.execute(text("INSERT INTO deskbuddy_migrations VALUES (:version)"), {"version": VERSION})
        if versions in ([], [VERSION]):
            migrate_assistant(connection)
        validate(connection)
        runtime = os.getenv("PG_RUNTIME_ROLE")
        if runtime:
            if not re.fullmatch(r"[a-z][a-z0-9_]{0,62}", runtime):
                raise RuntimeError("PG_RUNTIME_ROLE must be a simple PostgreSQL role name")
            names = ", ".join(model.__tablename__ for model in CORE + COORDINATION + ASSISTANT_TABLES)
            connection.execute(text(f"GRANT USAGE ON SCHEMA public TO {runtime}"))
            connection.execute(text(f"GRANT SELECT ON deskbuddy_migrations, assistant_migrations TO {runtime}"))
            connection.execute(text(f"GRANT SELECT, INSERT, UPDATE, DELETE ON {names} TO {runtime}"))
            connection.execute(text(f"GRANT USAGE, SELECT ON ALL SEQUENCES IN SCHEMA public TO {runtime}"))


def quiesce(db):
    # Serialize operator commands and fence active access while changing imported state.
    transaction_lock(db, LOCK_NAMESPACE)
    db.execute(text("SET LOCAL statement_timeout = 0"))
    db.execute(text("SET LOCAL idle_in_transaction_session_timeout = 0"))
    # Operators stop all processes first. These locks also drain transactions
    # already in flight before acquiring this exclusive cutover boundary.
    names = ", ".join(model.__tablename__ for model in CORE + COORDINATION + ASSISTANT_TABLES)
    db.execute(text(f"LOCK TABLE {names} IN ACCESS EXCLUSIVE MODE"))
    validate(db.connection())


def reconcile(db):
    for flow in db.scalars(select(Workflow).where(Workflow.status.in_(ACTIVE))).yield_per(256):
        reconcile_one(db, flow, "offline_recovery")
    db.execute(text("UPDATE commands SET status='unknown' WHERE status='pending'"))


def import_sqlite(source, database=engine, *, dry_run=False, maintenance_confirmed=False):
    """Copy one consistent schema-23 SQLite snapshot into an empty initialized target."""
    from db_backup import read_only, inspect as inspect_sqlite

    if not distributed(database) or (not dry_run and not maintenance_confirmed):
        raise RuntimeError("Import requires PostgreSQL and an explicit maintenance window")
    path = Path(source)
    source_db = read_only(path) if dry_run else closing(sqlite3.connect(
        path.resolve(strict=True).as_uri() + "?mode=rw", uri=True, timeout=3))
    with source_db as sqlite, Session(database) as db, db.begin():
        sqlite.execute("BEGIN" if dry_run else "BEGIN IMMEDIATE")
        if inspect_sqlite(sqlite) != 23:
            raise RuntimeError("SQLite source must be a verified schema-23 backup")
        quiesce(db)
        for model in CORE + COORDINATION + ASSISTANT_TABLES:
            if db.scalar(select(func.count()).select_from(model)):
                raise RuntimeError("PostgreSQL destination must be empty")
        result = {}
        existing = {row[0] for row in sqlite.execute("SELECT name FROM sqlite_master WHERE type='table'")}
        for model in CORE + ASSISTANT_TABLES:
            table = model.__table__
            if model in ASSISTANT_TABLES and table.name not in existing:
                continue
            names = tuple(column.name for column in table.columns)
            timestamp_columns = {column.name for column in table.columns if column.type.python_type is datetime}
            columns = ", ".join(names)
            cursor = sqlite.execute(f"SELECT {columns} FROM {table.name}")
            for batch in iter(lambda: cursor.fetchmany(500), []):
                records = []
                for row in batch:
                    record = dict(zip(names, row))
                    for column in table.columns:
                        if column.type.python_type is bool and record[column.name] is not None:
                            record[column.name] = bool(record[column.name])
                    for key in timestamp_columns:
                        if record[key] is not None:
                            record[key] = datetime.fromisoformat(record[key])
                    if model is Device:
                        digest = record["device_token"]
                        if (len(digest) != len(PREFIX) + 64 or not digest.startswith(PREFIX)
                                or any(char not in "0123456789abcdef" for char in digest[len(PREFIX):])):
                            raise RuntimeError("SQLite source requires hashed device credentials")
                        record["status"] = "offline"
                    if model is Workflow:
                        record["continue_on_error"] = bool(record["continue_on_error"])
                    records.append(record)
                db.execute(table.insert(), records)
            expected = sqlite.execute(f"SELECT count(*) FROM {table.name}").fetchone()[0]
            actual = db.scalar(select(func.count()).select_from(model))
            if expected != actual:
                raise RuntimeError("Transfer row counts differ")
            result[table.name] = actual
        reconcile(db)
        db.flush()
        if dry_run:
            db.rollback()
        else:
            # ALTER SEQUENCE is transactional, including if an earlier insert fails.
            for model in (User, Device, CommandLog, WorkflowStep):
                table = model.__tablename__
                next_id = db.scalar(select(func.coalesce(func.max(model.id), 0))) + 1
                sequence = db.scalar(text("SELECT pg_get_serial_sequence(:table, 'id')"), {"table": table})
                if not sequence:
                    raise RuntimeError("Primary key sequence is missing")
                db.execute(text(f"ALTER SEQUENCE {table}_id_seq RESTART WITH {next_id:d}"))
        return result


def reset_restored(database=engine):
    """Run offline after pg_restore and before opening network access."""
    with Session(database) as db, db.begin():
        quiesce(db)
        for model in COORDINATION:
            db.execute(model.__table__.delete())
        db.execute(text("UPDATE memory_settings SET enabled = false"))
        db.execute(text("UPDATE assistant_schedules SET state = 'paused' WHERE state = 'active'"))
        for user in db.scalars(select(User)).yield_per(256):
            user.token_version = uuid.uuid4().hex
        stamp = db_now(db)
        for device in db.scalars(select(Device)).yield_per(256):
            device.revoked_at = device.revoked_at or stamp
            device.device_token = hash_device_token(create_device_token())
            device.status = "offline"
        reconcile(db)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="operation", required=True)
    sub.add_parser("migrate")
    sub.add_parser("reset-restored")
    importer = sub.add_parser("import-sqlite")
    importer.add_argument("source", type=Path)
    importer.add_argument("--dry-run", action="store_true")
    importer.add_argument("--maintenance-confirmed", action="store_true")
    commands = parser.parse_args()
    try:
        if commands.operation == "migrate":
            migrate()
        elif commands.operation == "reset-restored":
            reset_restored()
        else:
            for table, count in import_sqlite(commands.source, dry_run=commands.dry_run,
                                              maintenance_confirmed=commands.maintenance_confirmed).items():
                print(f"{table} {count}")
    except (SQLAlchemyError, sqlite3.Error, OSError, RuntimeError, ValueError) as error:
        parser.exit(1, f"Database operation failed ({type(error).__name__}). Check schema and maintenance settings.\n")


if __name__ == "__main__":
    main()
