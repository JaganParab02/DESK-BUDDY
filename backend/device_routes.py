"""Authenticated device enrollment."""
import uuid
from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session
from sqlalchemy.exc import IntegrityError
from database import get_db
from models import User, Device
from schemas import DeviceRegisterRequest, DeviceRegisterResponse
from dependencies import get_current_user
from device_credentials import create_device_token, hash_device_token
from logger import api_logger

router = APIRouter(prefix="/devices", tags=["Devices"])

@router.post("/register", response_model=DeviceRegisterResponse, status_code=201)
def register_device(payload: DeviceRegisterRequest, db: Session = Depends(get_db), current_user: User = Depends(get_current_user)):
    device_id = f"DEV_{uuid.uuid4().hex.upper()}"
    token = create_device_token()
    db.add(Device(user_id=current_user.id, device_name=payload.device_name,
                  device_id=device_id, device_token=hash_device_token(token)))
    try:
        db.commit()
    except IntegrityError as exc:
        db.rollback()
        raise HTTPException(status_code=409, detail="Device registration conflict") from exc
    api_logger.info("Device registered: %s", device_id)
    return {"device_id": device_id, "device_token": token}
