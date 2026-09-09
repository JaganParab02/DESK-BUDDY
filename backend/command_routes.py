"""
command_routes.py — Command Execution & WebSocket Routes

Provides the POST /command endpoint (protected by JWT) and 
the WebSocket endpoint for agents (protected by device_token).
"""

import json
from fastapi import APIRouter, Depends, HTTPException, WebSocket, WebSocketDisconnect, status, Request
from sqlalchemy.orm import Session
from database import get_db, SessionLocal
from models import User, Device, CommandLog
from schemas import APICommandRequest
from dependencies import get_current_user
from websocket_manager import manager
from logger import api_logger

router = APIRouter(tags=["Commands & WebSockets"])

@router.websocket("/ws/agent/{device_id}")
async def websocket_endpoint(websocket: WebSocket, device_id: str, token: str):
    """
    WebSocket connection for the Desktop Agent.
    Requires a valid device_token passed as a query parameter (?token=...).
    """
    # Open a local DB session for this scope
    db = SessionLocal()
    try:
        # Verify device and token
        device = db.query(Device).filter(Device.device_id == device_id).first()
        if not device or device.device_token != token:
            api_logger.warning(f"Unauthorized WebSocket connection attempt for device {device_id}")
            await websocket.close(code=status.WS_1008_POLICY_VIOLATION)
            return

        # Mark as online
        device.status = "online"
        db.commit()
        
        await manager.connect(websocket, device_id)
        
        while True:
            data = await websocket.receive_json()
            api_logger.info(f"Received response from {device_id}: {data}")
            manager.receive_response(data)
            
    except WebSocketDisconnect:
        manager.disconnect(device_id)
        # Mark as offline
        if device:
            device.status = "offline"
            db.commit()
    except Exception as e:
        api_logger.error(f"WebSocket error for {device_id}: {e}")
        manager.disconnect(device_id)
        if device:
            device.status = "offline"
            db.commit()
    finally:
        db.close()


@router.post("/command")
async def execute_command(
    payload: APICommandRequest, 
    request: Request,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user)
):
    """
    Sends a command to the specified device.
    Verifies ownership and device online status before sending.
    """
    device_id = payload.device_id
    
    # 1. Verify device belongs to user
    device = db.query(Device).filter(Device.device_id == device_id, Device.user_id == current_user.id).first()
    if not device:
        raise HTTPException(status_code=403, detail="Device not found or not owned by user")
        
    # 2. Check if device is currently connected
    if device_id not in manager.active_connections:
        raise HTTPException(status_code=400, detail=f"Device {device_id} is currently offline")
        
    cmd_dict = payload.command.model_dump(exclude_unset=True)
    api_logger.info(f"User {current_user.email} sending command to {device_id}: {cmd_dict}")
    
    # 3. Create initial CommandLog entry
    log_entry = CommandLog(
        user_id=current_user.id,
        device_id=device_id,
        command_data=json.dumps(cmd_dict),
        status="pending"
    )
    db.add(log_entry)
    db.commit()
    db.refresh(log_entry)
    
    # 4. Send command via WebSocket and wait
    response = await manager.send_command_and_wait(device_id, cmd_dict, timeout=30)
    
    # Clean up request_id before returning to user
    if "request_id" in response:
        del response["request_id"]
        
    # 5. Update CommandLog with results
    log_entry.response_data = json.dumps(response)
    log_entry.status = response.get("status", "unknown")
    db.commit()
    
    return response
