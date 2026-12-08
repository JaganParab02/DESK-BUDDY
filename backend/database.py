"""Database selection, bounded pools, and common transaction primitives."""
import os
from datetime import datetime, timezone

from sqlalchemy import create_engine, event, text
from sqlalchemy.engine import make_url
from sqlalchemy.exc import ArgumentError
from sqlalchemy.orm import sessionmaker, declarative_base

from config import BASE_DIR, integer


def build_engine(url):
    try:
        url = make_url(url)
    except (ArgumentError, ValueError):
        raise RuntimeError("Invalid DATABASE_URL") from None
    if url.drivername in {"postgresql", "postgresql+psycopg"}:
        return create_engine(url.set(drivername="postgresql+psycopg"), hide_parameters=True,
                             pool_size=integer("DB_POOL_SIZE", 8, 2, 64),
                             max_overflow=0, pool_timeout=2, pool_pre_ping=True,
                             connect_args={"connect_timeout": 3, "options":
                                           "-c statement_timeout=5000 -c lock_timeout=2500 "
                                           "-c idle_in_transaction_session_timeout=8000"})
    if not url.drivername.startswith("sqlite"):
        raise RuntimeError("DATABASE_URL must select SQLite or PostgreSQL")
    database_engine = create_engine(url, hide_parameters=True,
                                    connect_args={"check_same_thread": False, "timeout": 5})

    @event.listens_for(database_engine, "connect")
    def enable_foreign_keys(connection, _record):
        connection.execute("PRAGMA foreign_keys=ON")

    return database_engine


SQLALCHEMY_DATABASE_URL = os.getenv("DATABASE_URL", f"sqlite:///{BASE_DIR / 'sqlite.db'}")
engine = build_engine(SQLALCHEMY_DATABASE_URL)
SessionLocal = sessionmaker(autoflush=False, bind=engine)
Base = declarative_base()


def distributed(bind=None):
    return (bind if bind is not None else engine).dialect.name == "postgresql"


def db_now(db):
    if distributed(db.get_bind()):
        return db.scalar(text("SELECT timezone('UTC', clock_timestamp())"))
    return datetime.now(timezone.utc).replace(tzinfo=None)


def transaction_lock(db, namespace, key=0):
    db.execute(text("SELECT pg_advisory_xact_lock(:namespace, :key)"),
               {"namespace": namespace, "key": key})


def get_db():
    with SessionLocal() as db:
        yield db
