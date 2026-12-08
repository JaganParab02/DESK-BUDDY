"""SQLite models for users, devices, command audits and durable workflows."""

from sqlalchemy import Boolean, Index, UniqueConstraint, Column, Integer, String, ForeignKey, DateTime, Text
from sqlalchemy.orm import relationship
from datetime import datetime
from database import Base

class User(Base):
    __tablename__ = "users"

    id = Column(Integer, primary_key=True, index=True)
    username = Column(String, unique=True, index=True, nullable=False)
    email = Column(String, unique=True, index=True, nullable=False)
    hashed_password = Column(String, nullable=False)
    token_version = Column(String, nullable=False, server_default="")
    created_at = Column(DateTime, default=datetime.utcnow)

    # Relationships
    devices = relationship("Device", back_populates="owner")
    commands = relationship("CommandLog", back_populates="user")


class Device(Base):
    __tablename__ = "devices"

    id = Column(Integer, primary_key=True, index=True)
    user_id = Column(Integer, ForeignKey("users.id"))
    device_name = Column(String, nullable=False)
    device_id = Column(String, unique=True, index=True, nullable=False)
    device_token = Column(String, nullable=False)
    status = Column(String, default="offline")
    last_seen = Column(DateTime, default=datetime.utcnow)
    revoked_at = Column(DateTime)

    # Relationships
    owner = relationship("User", back_populates="devices")
    commands = relationship("CommandLog", back_populates="device_rel")


class CommandLog(Base):
    __tablename__ = "commands"

    id = Column(Integer, primary_key=True, index=True)
    user_id = Column(Integer, ForeignKey("users.id"))
    device_id = Column(String, ForeignKey("devices.device_id"))
    command_data = Column(Text, nullable=False)  # Stored as JSON string
    response_data = Column(Text, nullable=True)  # Stored as JSON string
    status = Column(String, default="pending")   # pending, success, error, timeout
    timestamp = Column(DateTime, default=datetime.utcnow)

    # Relationships
    user = relationship("User", back_populates="commands")
    device_rel = relationship("Device", back_populates="commands")


class Workflow(Base):
    __tablename__ = "workflows"
    __table_args__ = (
        UniqueConstraint("user_id", "operation", "key_digest"),
        Index("ix_workflow_owner_created", "user_id", "created_at"),
    )

    id = Column(String, primary_key=True)
    user_id = Column(Integer, ForeignKey("users.id"), nullable=False)
    device_id = Column(String, ForeignKey("devices.device_id"), nullable=False)
    operation = Column(String, nullable=False)
    key_digest = Column(String)
    fingerprint = Column(String)
    continue_on_error = Column(Boolean, nullable=False)
    status = Column(String, nullable=False)
    error_code = Column(String)
    created_at = Column(DateTime, nullable=False)
    updated_at = Column(DateTime, nullable=False)
    started_at = Column(DateTime)
    finished_at = Column(DateTime, index=True)


class WorkflowStep(Base):
    __tablename__ = "workflow_steps"
    __table_args__ = (UniqueConstraint("workflow_id", "sequence"),)

    id = Column(Integer, primary_key=True)
    workflow_id = Column(String, ForeignKey("workflows.id", ondelete="CASCADE"), nullable=False)
    sequence = Column(Integer, nullable=False)
    action = Column(String, nullable=False)
    status = Column(String, nullable=False)
    request_id = Column(String, unique=True)
    log_id = Column(Integer, ForeignKey("commands.id"))
    started_at = Column(DateTime)
    finished_at = Column(DateTime)
    error_code = Column(String)
