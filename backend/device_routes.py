"""Owner-scoped device enrollment, discovery and credential management."""
import asyncio
import uuid
from datetime import datetime, timezone
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Path, Query, Response
from sqlalchemy import select, update
from sqlalchemy.orm import Session
from sqlalchemy.exc import IntegrityError
from database import db_now, distributed, get_db, SessionLocal
from coordination_models import DeviceRoute
from pg_sessions import invalidate
from models import User, Device
from notification_store import emit
from schemas import DeviceRegisterRequest, DeviceRegisterResponse
from dependencies import get_current_user
from device_credentials import create_device_token, hash_device_token
from logger import event
from websocket_manager import manager

router = APIRouter(prefix="/devices", tags=["Devices"])

@router.post("/register", response_model=DeviceRegisterResponse, status_code=201)
def register_device(payload: DeviceRegisterRequest, db: Session = Depends(get_db), current_user: User = Depends(get_current_user)):
    device_id = f"DEV_{uuid.uuid4().hex.upper()}"
    token = create_device_token()
    db.add(Device(user_id=current_user.id, device_name=payload.device_name,
                  device_id=device_id, device_token=hash_device_token(token)))
    try:
        db.flush()
        emit(db, current_user.id, "credential.enrolled", device_id, device_id)
        db.commit()
    except IntegrityError as exc:
        db.rollback()
        raise HTTPException(status_code=409, detail="Device registration conflict") from exc
    event("device_registered", device_id=device_id, user_id=current_user.id)
    return {"device_id": device_id, "device_token": token}


DeviceID = Annotated[str, Path(min_length=1, max_length=128)]


@router.get("")
def list_devices(db: Session = Depends(get_db), user: User = Depends(get_current_user),
                 after: int = Query(0, ge=0, le=2**63 - 1), limit: int = Query(50, ge=1, le=100)):
    devices = db.query(Device).filter(Device.user_id == user.id, Device.id > after).order_by(Device.id).limit(limit + 1).all()
    online = set()
    if distributed(db.get_bind()):
        online = set(db.scalars(select(DeviceRoute.device_id).where(
            DeviceRoute.device_id.in_([row.device_id for row in devices]), DeviceRoute.expires_at > db_now(db))))
    return {
        "items": [{"device_id": row.device_id, "device_name": row.device_name,
                   "status": "revoked" if row.revoked_at else presence(row, online, db),
                   "last_seen": row.last_seen, "revoked_at": row.revoked_at} for row in devices[:limit]],
        "next_after": devices[limit - 1].id if len(devices) > limit else None,
    }


def presence(device, online, db):
    if distributed(db.get_bind()):
        return "online" if device.device_id in online else "offline"
    return device.status


def change_credential(device_id, user_id, revoke):
    token = create_device_token()
    with SessionLocal.begin() as db:
        query = select(Device).filter_by(device_id=device_id, user_id=user_id)
        shared = distributed(db.get_bind())
        device = db.scalar(query.with_for_update() if shared else query)
        if device is None:
            raise HTTPException(404, "Device not found")
        if device.revoked_at is not None:
            if revoke:
                return None
            raise HTTPException(409, "Device revoked")
        transition = uuid.uuid4().hex
        emit(db, user_id, "credential.revoked" if revoke else "credential.rotated", device_id, transition)
        if device.status == "online":
            emit(db, user_id, "device.offline", device_id, transition)
        revoked_at = datetime.now(timezone.utc).replace(tzinfo=None) if revoke else None
        db.execute(update(Device).where(Device.id == device.id).values(
            device_token=hash_device_token(token), status="offline", revoked_at=revoked_at))
        if shared:
            invalidate(db, device_id)
    return None if revoke else token


async def change_session(device_id, user_id, revoke):
    async with manager.gate(device_id):
        token = await asyncio.to_thread(change_credential, device_id, user_id, revoke)
        await manager.invalidate(device_id)
        event("device_revoked" if revoke else "device_credential_rotated", device_id=device_id, user_id=user_id)
        return token


@router.post("/{device_id}/rotate", response_model=DeviceRegisterResponse)
async def rotate_device(device_id: DeviceID, user: User = Depends(get_current_user)):
    token = await asyncio.shield(change_session(device_id, user.id, revoke=False))
    return {"device_id": device_id, "device_token": token}


@router.delete("/{device_id}", status_code=204)
async def revoke_device(device_id: DeviceID, user: User = Depends(get_current_user)):
    await asyncio.shield(change_session(device_id, user.id, revoke=True))
    return Response(status_code=204)
