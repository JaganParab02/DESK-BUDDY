"""Stable SQLite path; sessions are short-lived and foreign keys are enforced."""
import os
from sqlalchemy import create_engine, event
from sqlalchemy.orm import sessionmaker, declarative_base
from config import BASE_DIR

SQLALCHEMY_DATABASE_URL = os.getenv("DATABASE_URL", f"sqlite:///{BASE_DIR / 'sqlite.db'}")
engine = create_engine(SQLALCHEMY_DATABASE_URL, hide_parameters=True,
    connect_args={"check_same_thread": False, "timeout": 5} if SQLALCHEMY_DATABASE_URL.startswith("sqlite") else {})

if SQLALCHEMY_DATABASE_URL.startswith("sqlite"):
    @event.listens_for(engine, "connect")
    def _enable_foreign_keys(connection, _record):
        cursor = connection.cursor()
        cursor.execute("PRAGMA foreign_keys=ON")
        cursor.close()

SessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)
Base = declarative_base()

def get_db():
    with SessionLocal() as db:
        yield db
