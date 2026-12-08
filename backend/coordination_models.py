"""PostgreSQL-only coordination rows. Workflow history lives in the shared ledger."""
from sqlalchemy import BigInteger, Boolean, Column, DateTime, ForeignKey, Index, Integer, LargeBinary, String

from database import Base


class DeviceRoute(Base):
    __tablename__ = "deskbuddy_device_routes"

    device_id = Column(String, ForeignKey("devices.device_id", ondelete="CASCADE"), primary_key=True)
    generation = Column(BigInteger, nullable=False, default=0)
    session_id = Column(String, unique=True)
    instance_id = Column(String, index=True)
    expires_at = Column(DateTime, index=True)
    session_expires_at = Column(DateTime)


class Job(Base):
    __tablename__ = "deskbuddy_jobs"

    workflow_id = Column(String, ForeignKey("workflows.id", ondelete="CASCADE"), primary_key=True)
    device_id = Column(String, ForeignKey("devices.device_id"), nullable=False, index=True)
    created_at = Column(DateTime, nullable=False, index=True)
    phase = Column(String, nullable=False, index=True)
    wants_reply = Column(Boolean, nullable=False)
    owner = Column(String, index=True)
    fence = Column(BigInteger, nullable=False, default=0)
    lease_until = Column(DateTime, index=True)
    session_id = Column(String)
    generation = Column(BigInteger)
    dispatch_id = Column(String, unique=True)
    step_sequence = Column(Integer)
    deadline = Column(DateTime, index=True)
    request = Column(LargeBinary)
    command = Column(LargeBinary)
    result = Column(LargeBinary)
    reply = Column(LargeBinary)
    available_until = Column(DateTime, index=True)

    __table_args__ = (Index("ix_deskbuddy_jobs_claim", "phase", "created_at", "workflow_id"),)


class WorkerHeartbeat(Base):
    __tablename__ = "deskbuddy_workers"

    owner = Column(String, primary_key=True)
    expires_at = Column(DateTime, nullable=False, index=True)


class Quota(Base):
    __tablename__ = "deskbuddy_quotas"

    key = Column(String(64), primary_key=True)
    shard = Column(Integer, nullable=False)
    expires_at = Column(DateTime, nullable=False)
    count = Column(Integer, nullable=False)

    __table_args__ = (Index("ix_deskbuddy_quotas_expiry", "shard", "expires_at"),)
