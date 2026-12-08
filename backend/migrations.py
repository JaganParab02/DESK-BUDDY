"""Additive SQLite migrations, run before reconciliation and request handling."""
from sqlalchemy import text
from database import Base
from models import User, Device, CommandLog, Workflow, WorkflowStep


def migrate(engine):
    with engine.begin() as conn:
        conn.execute(text("BEGIN IMMEDIATE"))
        Base.metadata.create_all(conn, tables=[User.__table__, Device.__table__, CommandLog.__table__])
        conn.execute(text("CREATE TABLE IF NOT EXISTS deskbuddy_migrations (version INTEGER PRIMARY KEY)"))
        version = conn.scalar(text("SELECT MAX(version) FROM deskbuddy_migrations"))
        if version is None:
            Base.metadata.create_all(conn, tables=[Workflow.__table__, WorkflowStep.__table__])
            conn.execute(text("INSERT INTO deskbuddy_migrations (version) VALUES (22)"))
        elif version != 22:
            raise RuntimeError("Unsupported workflow schema version")
