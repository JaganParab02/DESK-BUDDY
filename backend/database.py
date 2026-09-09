"""
database.py — Database Setup

Configures the SQLAlchemy engine for SQLite.
Creates a sessionmaker and a base declarative class.
Provides a dependency `get_db` for FastAPI routes.
"""

from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker, declarative_base

# SQLite database file URL
SQLALCHEMY_DATABASE_URL = "sqlite:///./sqlite.db"

# Create the database engine
# connect_args={"check_same_thread": False} is required for SQLite in FastAPI
engine = create_engine(
    SQLALCHEMY_DATABASE_URL, connect_args={"check_same_thread": False}
)

# Create a configured "Session" class
SessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)

# Create a declarative base class for our models
Base = declarative_base()

def get_db():
    """
    Dependency to yield a database session.
    Ensures the session is closed after the request is finished.
    """
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()
