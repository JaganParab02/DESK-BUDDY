"""Additive SQLite migrations, run before reconciliation and request handling."""
from sqlalchemy import text
from database import Base
from assistant_models import migrate_assistant
from models import User, Device, CommandLog, Workflow, WorkflowStep

SCHEMA_VERSION = 23

REDACT_COMMAND_AUDIT = """
    UPDATE commands
    SET command_data = json_object('action',
            CASE WHEN json_valid(command_data) THEN
                CASE WHEN json_extract(command_data, '$.action') IN
                    ('open_app', 'search_file', 'get_system_status', 'take_screenshot')
                THEN json_extract(command_data, '$.action') ELSE 'unknown' END
            ELSE 'unknown' END),
        response_data = CASE WHEN response_data IS NOT NULL
            THEN json_object('status',
                CASE WHEN status IN ('pending', 'success', 'error', 'timeout', 'denied', 'unknown')
                    THEN status ELSE 'unknown' END) END,
        status = CASE WHEN status IN ('pending', 'success', 'error', 'timeout', 'denied', 'unknown')
            THEN status ELSE 'unknown' END
"""


def has_column(connection, table, column):
    return any(row[1] == column for row in connection.exec_driver_sql(f"PRAGMA table_info({table})"))


def migrate(engine):
    with engine.begin() as conn:
        conn.execute(text("BEGIN IMMEDIATE"))
        conn.execute(text("CREATE TABLE IF NOT EXISTS deskbuddy_migrations (version INTEGER PRIMARY KEY)"))
        versions = conn.scalars(text("SELECT version FROM deskbuddy_migrations ORDER BY version")).all()
        tables = [User.__table__, Device.__table__, CommandLog.__table__, Workflow.__table__, WorkflowStep.__table__]
        if not versions:
            Base.metadata.create_all(conn, tables=tables)
            conn.execute(text("INSERT INTO deskbuddy_migrations (version) VALUES (22)"))
            versions = [22]
        existing = set(conn.scalars(text("SELECT name FROM sqlite_master WHERE type = 'table'")))
        if not {table.name for table in tables} <= existing:
            raise RuntimeError("Missing DeskBuddy tables in versioned database")
        if versions == [22]:
            if not has_column(conn, "users", "token_version"):
                conn.exec_driver_sql("ALTER TABLE users ADD COLUMN token_version VARCHAR NOT NULL DEFAULT ''")
            if not has_column(conn, "devices", "revoked_at"):
                conn.exec_driver_sql("ALTER TABLE devices ADD COLUMN revoked_at DATETIME")
            conn.exec_driver_sql("PRAGMA secure_delete=ON")
            conn.exec_driver_sql(REDACT_COMMAND_AUDIT)
            conn.execute(text("INSERT INTO deskbuddy_migrations (version) VALUES (:version)"),
                         {"version": SCHEMA_VERSION})
        elif versions != [22, SCHEMA_VERSION]:
            raise RuntimeError("Unsupported workflow schema version")
        if not (has_column(conn, "users", "token_version") and has_column(conn, "devices", "revoked_at")):
            raise RuntimeError("Missing credential lifecycle columns")
        migrate_assistant(conn)
