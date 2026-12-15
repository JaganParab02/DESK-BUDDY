"""Durable assistant state. Conversation continuations are client-held."""
from uuid import uuid4
from sqlalchemy import Boolean, Column, DateTime, ForeignKey, Integer, String, UniqueConstraint, inspect, text
from database import Base


def identity():
    return uuid4().hex


class MemorySettings(Base):
    __tablename__ = "memory_settings"
    user_id = Column(Integer, ForeignKey("users.id"), primary_key=True)
    enabled = Column(Boolean, nullable=False, default=False)
    retention_days = Column(Integer, nullable=False, default=30)


class Memory(Base):
    __tablename__ = "assistant_memories"
    id = Column(String, primary_key=True, default=identity)
    user_id = Column(Integer, ForeignKey("users.id"), nullable=False, index=True)
    category = Column(String, nullable=False)
    value = Column(String, nullable=False)
    importance = Column(Integer, nullable=False)
    source = Column(String, nullable=False)
    pending = Column(Boolean, nullable=False)
    created_at = Column(DateTime, nullable=False)
    updated_at = Column(DateTime, nullable=False)
    expires_at = Column(DateTime, nullable=False, index=True)


class Schedule(Base):
    __tablename__ = "assistant_schedules"
    id = Column(String, primary_key=True, default=identity)
    user_id = Column(Integer, ForeignKey("users.id"), nullable=False, index=True)
    credential_version = Column(String, nullable=False)
    device_generation = Column(String)
    specification = Column(String, nullable=False)
    state = Column(String, nullable=False)
    next_at = Column(DateTime, nullable=False, index=True)
    remaining = Column(Integer, nullable=False)


class Occurrence(Base):
    __tablename__ = "assistant_occurrences"
    __table_args__ = (UniqueConstraint("schedule_id", "due_at"),)
    id = Column(String, primary_key=True, default=identity)
    schedule_id = Column(String, ForeignKey("assistant_schedules.id", ondelete="CASCADE"), nullable=False)
    due_at = Column(DateTime, nullable=False)
    outcome = Column(String, nullable=False)
    pending_workflows = Column(Integer)


ASSISTANT_TABLES = (MemorySettings, Memory, Schedule, Occurrence)


def validate_assistant(conn):
    schema = inspect(conn)
    if conn.scalars(text("SELECT version FROM assistant_migrations")).all() != [30]:
        raise RuntimeError("Unsupported assistant schema")
    for model in ASSISTANT_TABLES:
        table = model.__table__
        if not {col.name for col in table.columns} <= {col["name"] for col in schema.get_columns(table.name)}:
            raise RuntimeError("Assistant schema incomplete")


def migrate_assistant(conn):
    conn.execute(text("CREATE TABLE IF NOT EXISTS assistant_migrations (version INTEGER PRIMARY KEY)"))
    if not conn.scalar(text("SELECT count(*) FROM assistant_migrations")):
        if any(inspect(conn).has_table(m.__tablename__) for m in ASSISTANT_TABLES):
            raise RuntimeError("Unversioned assistant tables")
        Base.metadata.create_all(conn, tables=[m.__table__ for m in ASSISTANT_TABLES])
        conn.execute(text("INSERT INTO assistant_migrations VALUES (30)"))
    validate_assistant(conn)
