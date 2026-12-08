"""Connection-scoped response correlation and deterministic cleanup."""
import asyncio
import logging
import uuid
import time
from dataclasses import dataclass
from typing import Any
from fastapi import WebSocket
from config import settings
from logger import event

@dataclass
class PendingRequest:
    device_id: str
    websocket: WebSocket
    future: asyncio.Future

class ConnectionManager:
    def __init__(self, max_pending: int = 128, max_per_device: int = 4):
        self.active_connections: dict[str, WebSocket] = {}
        self.pending_requests: dict[str, PendingRequest] = {}
        self.max_pending = max_pending
        self.max_per_device = max_per_device
        self._connecting: set[str] = set()
        self._deadlines: dict[str, float] = {}
        self._device_counts: dict[str, int] = {}
        self.reset_locks()

    def reset_locks(self):
        self._locks = tuple(asyncio.Lock() for _ in range(64))

    def gate(self, device_id):
        return self._locks[hash(device_id) % len(self._locks)]

    async def invalidate(self, device_id):
        """Called with the device gate held after a durable credential change."""
        websocket = self.active_connections.get(device_id)
        if websocket is not None:
            self.disconnect(device_id, websocket)
            try:
                await asyncio.wait_for(websocket.close(code=1008), timeout=2)
            except Exception:
                event("agent_close_failed", level=logging.WARNING, device_id=device_id)

    async def connect(self, websocket: WebSocket, device_id: str) -> bool:
        if device_id in self.active_connections or device_id in self._connecting:
            await websocket.close(code=1008)
            return False
        self._connecting.add(device_id)
        try:
            await websocket.accept()
            self.active_connections[device_id] = websocket
            self._deadlines[device_id] = time.monotonic() + settings.socket_lifetime
            return True
        finally:
            self._connecting.discard(device_id)

    def disconnect(self, device_id: str, websocket: WebSocket) -> bool:
        if self.active_connections.get(device_id) is not websocket:
            return False
        del self.active_connections[device_id]
        self._deadlines.pop(device_id, None)
        for pending in list(self.pending_requests.values()):
            if pending.websocket is websocket and not pending.future.done():
                pending.future.set_result({"status": "unknown", "message": "Device disconnected; execution outcome may be unknown"})
        return True

    def remaining(self, device_id):
        return self._deadlines.get(device_id, float("inf")) - time.monotonic()

    def is_current(self, device_id, websocket):
        return self.active_connections.get(device_id) is websocket and self.remaining(device_id) > 0

    async def send_command_and_wait(self, device_id: str, command: dict, timeout: float = settings.command_timeout, *,
                                    request_id: str | None = None, expected_session=None) -> dict:
        websocket = self.active_connections.get(device_id)
        if expected_session is not None and websocket is not expected_session:
            return {"status": "unknown", "message": "Session ended"}
        if websocket is None:
            return {"status": "error", "message": "Device offline"}
        if len(self.pending_requests) >= self.max_pending or self._device_counts.get(device_id, 0) >= self.max_per_device:
            return {"status": "error", "message": "Device or server busy"}
        request_id = request_id or str(uuid.uuid4())
        future = asyncio.get_running_loop().create_future()
        self.pending_requests[request_id] = PendingRequest(device_id, websocket, future)
        self._device_counts[device_id] = self._device_counts.get(device_id, 0) + 1
        # A timed-out command must not be blindly retried: the agent may already have acted.
        envelope = {**command, "request_id": request_id, "expires_at": time.time() + timeout}
        try:
            async def exchange():
                async with self.gate(device_id):
                    if not self.is_current(device_id, websocket):
                        return {"status": "unknown", "message": "Session ended"}
                    await websocket.send_json(envelope)
                return await future
            return await asyncio.wait_for(exchange(), timeout=timeout)
        except asyncio.TimeoutError:
            event("command_timeout", level=logging.WARNING, dispatch_id=request_id)
            return {"status": "timeout", "message": "Command timed out; execution outcome may be unknown"}
        except Exception:
            event("command_transport_failure", level=logging.WARNING, dispatch_id=request_id)
            return {"status": "unknown", "message": "Communication failed; execution outcome may be unknown"}
        finally:
            self.pending_requests.pop(request_id, None)
            if not future.done():
                future.cancel()
            remaining = self._device_counts[device_id] - 1
            if remaining:
                self._device_counts[device_id] = remaining
            else:
                self._device_counts.pop(device_id, None)

    def receive_response(self, device_id: str, websocket: WebSocket, response: Any) -> bool:
        if not isinstance(response, dict) or not isinstance(response.get("request_id"), str):
            return False
        pending = self.pending_requests.get(response["request_id"])
        if (pending is None or pending.device_id != device_id or pending.websocket is not websocket
                or not self.is_current(device_id, websocket) or pending.future.done()):
            return False
        # Do not accept arbitrary status values or echo the correlation ID to clients.
        if not isinstance(response.get("status"), str) or response["status"] not in {"success", "error", "timeout", "denied"}:
            pending.future.set_result({"status": "unknown", "message": "Invalid device response"})
            return False
        pending.future.set_result({k: v for k, v in response.items() if k != "request_id"})
        return True

manager = ConnectionManager()
