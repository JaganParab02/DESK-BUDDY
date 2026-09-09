"""
models.py — SQLAlchemy Database Models

Defines the structure of the SQLite tables for Users, Devices, and Command Logs.
"""

from sqlalchemy import Column, Integer, String, ForeignKey, DateTime, Text
from sqlalchemy.orm import relationship
from datetime import datetime
from database import Base

class User(Base):
    __tablename__ = "users"

    id = Column(Integer, primary_key=True, index=True)
    username = Column(String, unique=True, index=True, nullable=False)
    email = Column(String, unique=True, index=True, nullable=False)
    hashed_password = Column(String, nullable=False)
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
