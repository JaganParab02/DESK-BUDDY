"""Authenticated REST commands and outbound desktop-agent WebSocket sessions."""
import asyncio
import logging
from uuid import uuid4
from fastapi import APIRouter, Header, Depends, HTTPException, WebSocket, WebSocketDisconnect
from fastapi.responses import JSONResponse
from sqlalchemy.exc import SQLAlchemyError
from agent_messages import decode
import database
import pg_queue
from models import User
from dependencies import get_current_user
from schemas import APICommandRequest, NaturalLanguageRequest, ReviewedPlan, WorkflowPlan
import workflow_store as store
from websocket_manager import manager
from command_service import owns_device, authenticate_device, update_presence
from workflow_service import execute_workflow
from inference_service import inference, InferenceBusy, InferenceTimeout
from ai.exceptions import AIEngineError
from config import integer, service_role, settings
from logger import event
from protection import check_limit, count

router = APIRouter(tags=["Commands & WebSockets"])

@router.websocket("/ws/agent/{device_id}")
async def websocket_endpoint(websocket: WebSocket, device_id: str):
    header = websocket.headers.get("authorization", "")
    scheme, _, token = header.partition(" ")
    if (scheme.lower() != "bearer" or not token or len(token) > 256 or len(device_id) > 128
            or websocket.headers.get("origin") not in (None, *settings.origins)):
        await websocket.close(code=1008)
        return
    if service_role() == "api":
        await websocket.close(code=1008)
        return
    if database.distributed():
        from pg_gateway import gateway
        await gateway.accept(websocket, device_id, token)
        return

    session_id = None
    close_code = 1011
    try:
        async with manager.gate(device_id):
            if not await asyncio.to_thread(authenticate_device, device_id, token):
                event("agent_auth_rejected", level=logging.WARNING)
                close_code = 1008
                return
            try:
                check_limit("ws_device", device_id, settings.socket_rate)
            except HTTPException:
                close_code = 1008
                return
            if not await manager.connect(websocket, device_id):
                close_code = None  # Duplicate connection already closed.
                return
            session_id = uuid4().hex
            await asyncio.to_thread(update_presence, device_id, "online")
        event("agent_connected", device_id=device_id, session_id=session_id)
        while True:
            remaining = manager.remaining(device_id)
            raw = await asyncio.wait_for(websocket.receive(), timeout=min(settings.socket_idle, remaining))
            if raw["type"] == "websocket.disconnect":
                raise WebSocketDisconnect(raw["code"])
            text = raw.get("text")
            if text is None:
                close_code = 1003
                break
            if len(text.encode("utf-8")) > settings.socket_bytes:
                close_code = 1009
                event("agent_message_too_large", level=logging.WARNING, session_id=session_id)
                break
            try:
                check_limit("ws_message", device_id, settings.socket_message_rate)
            except HTTPException:
                close_code = 1008
                break
            try:
                data = decode(text)
            except (ValueError, RecursionError):
                close_code = 1008
                break
            async with manager.gate(device_id):
                if manager.active_connections.get(device_id) is not websocket:
                    close_code = None  # Credential management already closed it.
                    break
                if data.get("type") == "heartbeat" or manager.receive_response(device_id, websocket, data):
                    await asyncio.to_thread(update_presence, device_id, "online")
    except WebSocketDisconnect:
        close_code = None
    except TimeoutError:
        close_code = 1001
    except Exception:
        event("agent_session_error", level=logging.WARNING, session_id=session_id)
    finally:
        async with manager.gate(device_id):
            if manager.disconnect(device_id, websocket):
                try:
                    await asyncio.to_thread(update_presence, device_id, "offline")
                except Exception:
                    event("agent_presence_error", level=logging.WARNING, session_id=session_id)
            elif session_id is not None:
                close_code = None
            if close_code is not None:
                try:
                    await asyncio.wait_for(websocket.close(code=close_code), timeout=2)
                except Exception:
                    event("agent_close_error", level=logging.WARNING, session_id=session_id)
        if session_id is not None:
            event("agent_disconnected", device_id=device_id, session_id=session_id, close_code=close_code)


KeyHeader = Header(None, alias="Idempotency-Key", min_length=1, max_length=128,
                   pattern=r"^[A-Za-z0-9._~-]+$")
PreferHeader = Header(None, alias="Prefer", max_length=128)


async def submit_shared(payload, user_id, key, operation, asynchronous):
    try:
        identity, status, fresh = await asyncio.to_thread(
            pg_queue.enqueue, user_id, operation, payload, key, not asynchronous)
    except store.KeyConflict:
        raise HTTPException(409, "Key already used for a different request") from None
    except (pg_queue.QueueFull, SQLAlchemyError):
        raise HTTPException(503, "Workflow queue unavailable or full", headers={"Retry-After": "1"}) from None
    summary = {"workflow_id": identity, "workflow_status": status}
    if asynchronous:
        return JSONResponse(summary, 202, headers={"Location": f"/workflows/{identity}",
                          "Preference-Applied": "respond-async", "X-Workflow-ID": identity})
    if not fresh:
        return summary
    event("workflow_queued", workflow_id=identity, device_id=payload.device_id, user_id=user_id)
    headers = {"X-Workflow-ID": identity}
    try:
        async with asyncio.timeout(integer("WORKFLOW_HTTP_WAIT", 300, 1, 900)):
            while True:
                reply = await asyncio.to_thread(pg_queue.read_reply, identity)
                if reply is not None:
                    if reply["code"] >= 400:
                        raise HTTPException(reply["code"], reply["body"]["detail"], headers=headers)
                    return reply["body"]
                await asyncio.sleep(0.15)
    except TimeoutError:
        raise HTTPException(504, "Workflow accepted; check history", headers=headers) from None
    except SQLAlchemyError:
        raise HTTPException(503, "Workflow accepted; check history", headers=headers) from None


async def submit(payload, user_id, key, operation, prefer=None):
    if service_role() == "gateway":
        raise HTTPException(404, "Endpoint unavailable")
    device_id = payload.device_id
    if not await asyncio.to_thread(owns_device, user_id, device_id):
        raise HTTPException(403, "Device not found or not owned by user")
    asynchronous = "respond-async" in {part.strip().lower() for part in (prefer or "").split(",")}
    if database.distributed():
        await asyncio.to_thread(check_limit, "command_user", user_id, settings.command_rate)
        await asyncio.to_thread(check_limit, "command_device", device_id, settings.device_rate)
        return await submit_shared(payload, user_id, key, operation, asynchronous)
    if asynchronous:
        raise HTTPException(409, "Asynchronous submissions require PostgreSQL")
    check_limit("command_user", user_id, settings.command_rate)
    check_limit("command_device", device_id, settings.device_rate)
    try:
        identity, status, fresh = await asyncio.to_thread(store.reserve, user_id, operation, payload, key)
    except store.KeyConflict:
        raise HTTPException(409, "Key already used for a different request") from None
    if not fresh:
        return {"workflow_id": identity, "workflow_status": status}

    count("active_workflows")
    event("workflow_submitted", workflow_id=identity, device_id=device_id, user_id=user_id)
    try:
        session = manager.active_connections.get(device_id)
        if session is None:
            raise HTTPException(409, "Device is offline")
        natural = isinstance(payload, NaturalLanguageRequest)
        plan = await resolve_plan(payload)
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
            if result["status"] != "success":
                count("command_failures")
            status = await asyncio.to_thread(store.finish, identity, sequence, request_id, result["status"])
            return result

        response = await execute_workflow(plan, execute_step, natural and payload.continue_on_error,
                                          workflow_id=identity)
        if isinstance(payload, APICommandRequest):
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
            event("workflow_reconciliation_pending", level=logging.ERROR, workflow_id=identity)
        raise HTTPException(503, "Workflow interrupted; check history", headers={"X-Workflow-ID": identity}) from None
    finally:
        count("active_workflows", -1)


async def resolve_plan(payload):
    if isinstance(payload, ReviewedPlan):
        return payload.plan
    if isinstance(payload, NaturalLanguageRequest):
        return await plan_request(payload.text)
    return WorkflowPlan(steps=[payload.command])


@router.post("/assistant/plans/submit")
async def submit_reviewed(payload: ReviewedPlan, current_user: User = Depends(get_current_user),
                          key: str | None = KeyHeader, prefer: str | None = PreferHeader):
    if not key:
        raise HTTPException(422, "Idempotency-Key required")
    from assistant_receipts import issue
    response = await submit(payload, current_user.id, key, "reviewed", prefer)
    return issue(current_user, payload.device_id, response)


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
        event("provider_unavailable", level=logging.WARNING)
        raise HTTPException(502, "AI provider unavailable") from None


@router.post("/command")
async def execute_command(payload: APICommandRequest, current_user: User = Depends(get_current_user),
                          key: str | None = KeyHeader, prefer: str | None = PreferHeader):
    return await submit(payload, current_user.id, key, "command", prefer)


@router.post("/command/natural")
async def execute_natural_command(payload: NaturalLanguageRequest, current_user: User = Depends(get_current_user),
                                  key: str | None = KeyHeader, prefer: str | None = PreferHeader):
    return await submit(payload, current_user.id, key, "natural", prefer)
