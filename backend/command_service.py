"""Short-lived database sessions and redacted execution audit records."""
import asyncio
import json
from datetime import datetime, timezone
from database import SessionLocal
from models import Device, CommandLog
from device_credentials import verify_device_token
from websocket_manager import manager
from logger import api_logger


def owns_device(user_id: int, device_id: str) -> bool:
    with SessionLocal() as db:
        return db.query(Device.id).filter(Device.device_id == device_id, Device.user_id == user_id).first() is not None


def authenticate_device(device_id: str, token: str) -> bool:
    with SessionLocal() as db:
        device = db.query(Device).filter(Device.device_id == device_id).first()
        return bool(device and verify_device_token(token, device.device_token))


def update_presence(device_id: str, status: str):
    with SessionLocal() as db:
        device = db.query(Device).filter(Device.device_id == device_id).first()
        if device:
            device.status = status
            device.last_seen = datetime.now(timezone.utc).replace(tzinfo=None)
            db.commit()


def _start_log(user_id: int, device_id: str, command: dict) -> int:
    with SessionLocal() as db:
        entry = CommandLog(user_id=user_id, device_id=device_id,
                           command_data=json.dumps({"action": command["action"]}), status="pending")
        db.add(entry)
        db.commit()
        db.refresh(entry)
        return entry.id


def _finish_log(log_id: int, status: str):
    with SessionLocal() as db:
        entry = db.get(CommandLog, log_id)
        if entry:
            entry.status = status
            # Never persist filenames, screenshots, user prompts, tokens, or full agent responses.
            entry.response_data = json.dumps({"status": status})
            db.commit()


async def execute_logged_step(user_id: int, device_id: str, command: dict) -> dict:
    log_id = await asyncio.to_thread(_start_log, user_id, device_id, command)
    status = "unknown"
    try:
        result = await manager.send_command_and_wait(device_id, command)
        status = result.get("status", "error")
        return result
    finally:
        try:
            await asyncio.shield(asyncio.to_thread(_finish_log, log_id, status))
        except Exception:
            # A failed audit update must not cause an automatic replay of a side effect.
            api_logger.error("Unable to finalize command audit record %s", log_id)
