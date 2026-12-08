"""Authenticated REST commands and outbound desktop-agent WebSocket sessions."""
import asyncio
import json
from fastapi import APIRouter, Header, Depends, HTTPException, WebSocket, WebSocketDisconnect
from models import User
from dependencies import get_current_user
from schemas import APICommandRequest, NaturalLanguageRequest, WorkflowPlan
import workflow_store as store
from websocket_manager import manager
from command_service import owns_device, authenticate_device, update_presence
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


KeyHeader = Header(None, alias="Idempotency-Key", min_length=1, max_length=128,
                   pattern=r"^[A-Za-z0-9._~-]+$")


async def submit(payload, user_id, key, operation):
    device_id = payload.device_id
    if not await asyncio.to_thread(owns_device, user_id, device_id):
        raise HTTPException(403, "Device not found or not owned by user")
    try:
        identity, status, fresh = await asyncio.to_thread(store.reserve, user_id, operation, payload, key)
    except store.KeyConflict:
        raise HTTPException(409, "Key already used for a different request") from None
    if not fresh:
        return {"workflow_id": identity, "workflow_status": status}

    try:
        session = manager.active_connections.get(device_id)
        if session is None:
            raise HTTPException(409, "Device is offline")
        natural = isinstance(payload, NaturalLanguageRequest)
        if natural:
            plan = await plan_request(payload.text)
        else:
            plan = WorkflowPlan(steps=[payload.command])
        if not await asyncio.to_thread(owns_device, user_id, device_id):
            raise HTTPException(403, "Device not found or not owned by user")
        if manager.active_connections.get(device_id) is not session:
            raise HTTPException(409, "Device session ended")
        await asyncio.to_thread(store.save_plan, identity, plan)
        sequence = 0
        async def execute_step(command):
            nonlocal sequence, status
            sequence += 1
            request_id = await asyncio.to_thread(store.dispatch, identity, sequence)
            result = await manager.send_command_and_wait(device_id, command, request_id=request_id,
                                                         expected_session=session)
            status = await asyncio.to_thread(store.finish, identity, sequence, request_id, result["status"])
            return result

        response = await execute_workflow(plan, execute_step, natural and payload.continue_on_error,
                                          workflow_id=identity)
        if not natural:
            response = response["steps"][0]["result"]
        return {**response, "workflow_id": identity, "workflow_status": status}
    except HTTPException as exc:
        await asyncio.to_thread(store.abort, identity, f"submission_{exc.status_code}")
        exc.headers = {"X-Workflow-ID": identity}
        raise
    except asyncio.CancelledError:
        await asyncio.shield(asyncio.to_thread(store.abort, identity, "request_cancelled"))
        raise
    except Exception:
        # If storage remains unavailable, the committed marker survives for startup reconciliation.
        try:
            await asyncio.to_thread(store.abort, identity, "execution_interrupted")
        except Exception:
            api_logger.error("workflow_id=%s status=reconciliation_pending", identity)
        raise HTTPException(503, "Workflow interrupted; check history", headers={"X-Workflow-ID": identity}) from None


async def plan_request(prompt):
    try:
        plan = await inference.plan(prompt)
        return WorkflowPlan.model_validate(plan.model_dump() if isinstance(plan, WorkflowPlan) else plan)
    except InferenceBusy:
        raise HTTPException(503, "AI engine busy") from None
    except InferenceTimeout:
        raise HTTPException(504, "AI planning timed out") from None
    except (AIEngineError, ValueError):
        raise HTTPException(422, "AI could not produce a valid plan") from None
    except Exception:
        raise HTTPException(502, "AI provider unavailable") from None


@router.post("/command")
async def execute_command(payload: APICommandRequest, current_user: User = Depends(get_current_user),
                          key: str | None = KeyHeader):
    return await submit(payload, current_user.id, key, "command")


@router.post("/command/natural")
async def execute_natural_command(payload: NaturalLanguageRequest, current_user: User = Depends(get_current_user),
                                  key: str | None = KeyHeader):
    return await submit(payload, current_user.id, key, "natural")
