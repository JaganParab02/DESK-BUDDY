"""Device authentication, ownership and presence using short-lived database sessions."""
from datetime import datetime, timezone
from database import SessionLocal
from models import Device
from device_credentials import verify_device_token


def owns_device(user_id: int, device_id: str) -> bool:
    with SessionLocal() as db:
        return db.query(Device.id).filter(Device.device_id == device_id, Device.user_id == user_id,
                                          Device.revoked_at.is_(None)).first() is not None


def authenticate_device(device_id: str, token: str) -> bool:
    with SessionLocal() as db:
        device = db.query(Device).filter(Device.device_id == device_id).first()
        return bool(device and device.revoked_at is None and verify_device_token(token, device.device_token))


def update_presence(device_id: str, status: str):
    with SessionLocal() as db:
        device = db.query(Device).filter(Device.device_id == device_id).first()
        if device:
            device.status = status
            device.last_seen = datetime.now(timezone.utc).replace(tzinfo=None)
            db.commit()
