"""Authenticated REST commands and outbound desktop-agent WebSocket sessions."""
import asyncio
import json
from fastapi import APIRouter, Depends, HTTPException, WebSocket, WebSocketDisconnect
from models import User
from dependencies import get_current_user
from schemas import APICommandRequest, NaturalLanguageRequest
from websocket_manager import manager
from command_service import owns_device, authenticate_device, update_presence, execute_logged_step
from workflow_service import execute_workflow
from inference_service import inference, InferenceBusy, InferenceTimeout
from ai.exceptions import AIEngineError
from logger import api_logger

router = APIRouter(tags=["Commands & WebSockets"])

@router.websocket("/ws/agent/{device_id}")
async def websocket_endpoint(websocket: WebSocket, device_id: str):
    header = websocket.headers.get("authorization", "")
    scheme, _, token = header.partition(" ")
    if scheme.lower() != "bearer" or not token or len(token) > 256:
        await websocket.close(code=1008)
        return
    if not await asyncio.to_thread(authenticate_device, device_id, token):
        await websocket.close(code=1008)
        return
    if not await manager.connect(websocket, device_id):
        return
    try:
        await asyncio.to_thread(update_presence, device_id, "online")
        while True:
            raw = await asyncio.wait_for(websocket.receive_text(), timeout=75)
            if len(raw) > 262144:
                await websocket.close(code=1009)
                break
            data = json.loads(raw)
            if not isinstance(data, dict):
                await websocket.close(code=1008)
                break
            if data.get("type") == "heartbeat":
                await asyncio.to_thread(update_presence, device_id, "online")
            elif manager.receive_response(device_id, websocket, data):
                await asyncio.to_thread(update_presence, device_id, "online")
    except WebSocketDisconnect:
        pass
    except asyncio.TimeoutError:
        await websocket.close(code=1001)
    except Exception:
        api_logger.warning("Agent connection ended: %s", device_id)
        try:
            await websocket.close(code=1011)
        except Exception:
            pass
    finally:
        # Resolve waiting requests immediately and prevent a new connection from
        # racing the old session's persisted presence update.
        if manager.disconnect(device_id, websocket, reserve=True):
            try:
                await asyncio.to_thread(update_presence, device_id, "offline")
            except Exception:
                api_logger.warning("Unable to update device presence: %s", device_id)
            finally:
                manager.release_closed_session(device_id)

async def authorize(user_id: int, device_id: str):
    if not await asyncio.to_thread(owns_device, user_id, device_id):
        raise HTTPException(status_code=403, detail="Device not found or not owned by user")
    if device_id not in manager.active_connections:
        raise HTTPException(status_code=409, detail="Device is offline")

@router.post("/command")
async def execute_command(payload: APICommandRequest, current_user: User = Depends(get_current_user)):
    user_id = current_user.id
    await authorize(user_id, payload.device_id)
    return await execute_logged_step(user_id, payload.device_id, payload.command.model_dump())

@router.post("/command/natural")
async def execute_natural_command(payload: NaturalLanguageRequest, current_user: User = Depends(get_current_user)):
    user_id = current_user.id
    await authorize(user_id, payload.device_id)
    try:
        plan = await inference.plan(payload.text)
    except InferenceBusy:
        raise HTTPException(status_code=503, detail="AI engine busy")
    except InferenceTimeout:
        raise HTTPException(status_code=504, detail="AI planning timed out")
    except AIEngineError:
        raise HTTPException(status_code=422, detail="AI could not produce a valid plan")
    except Exception:
        api_logger.warning("AI planning failed")
        raise HTTPException(status_code=502, detail="AI provider unavailable")
    # Recheck authorization/connection after inference; it may have taken time.
    await authorize(user_id, payload.device_id)
    async def execute_step(command):
        return await execute_logged_step(user_id, payload.device_id, command)
    return await execute_workflow(plan, execute_step, payload.continue_on_error)
