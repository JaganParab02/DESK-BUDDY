"""
device_routes.py — Device Management Routes

Provides endpoints for authenticated users to register devices.
"""

import uuid
import secrets
from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session
from database import get_db
from models import User, Device
from schemas import DeviceRegisterRequest, DeviceRegisterResponse
from dependencies import get_current_user
from logger import api_logger

router = APIRouter(prefix="/devices", tags=["Devices"])

@router.post("/register", response_model=DeviceRegisterResponse)
def register_device(
    payload: DeviceRegisterRequest, 
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user)
):
    """
    Registers a new device for the authenticated user.
    Generates a unique device_id and a secure device_token.
    """
    device_id = f"DEV_{uuid.uuid4().hex[:8].upper()}"
    device_token = secrets.token_urlsafe(32)

    new_device = Device(
        user_id=current_user.id,
        device_name=payload.device_name,
        device_id=device_id,
        device_token=device_token
    )
    
    db.add(new_device)
    db.commit()
    db.refresh(new_device)
    
    api_logger.info(f"User {current_user.email} registered device {device_id}")
    
    return {
        "device_id": device_id,
        "device_token": device_token
    }
