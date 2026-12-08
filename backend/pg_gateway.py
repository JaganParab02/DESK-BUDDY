"""Socket ownership is local. PostgreSQL holds routing and delivery authority."""
import asyncio
import logging
import time
from uuid import uuid4

from fastapi import HTTPException, WebSocketDisconnect

import pg_queue
import pg_sessions
from agent_messages import decode, response
from config import settings
from logger import INSTANCE_ID, event
from protection import check_limit

POLL_SECONDS = 0.15


class Gateway:
    def __init__(self, instance=None):
        self.instance = instance or uuid4().hex
        self.connections = {}
        self.healthy = False

    async def close(self, socket, code):
        try:
            await asyncio.wait_for(socket.close(code=code), timeout=1)
        except Exception:
            event("agent_close_failed", level=logging.DEBUG, instance_id=self.instance)

    async def pump(self):
        last_renew = 0
        try:
            while True:
                self.healthy = True
                try:
                    sessions = set(self.connections)
                    renew = time.monotonic() - last_renew >= 2
                    current = await asyncio.to_thread(pg_sessions.refresh, self.instance, sessions, renew)
                    if renew:
                        last_renew = time.monotonic()
                    for identity in sessions - current:
                        entry = self.connections.pop(identity, None)
                        if entry:
                            await self.close(entry[1], 1008)
                    if self.connections:
                        deliveries = await asyncio.to_thread(pg_queue.ready_dispatches, self.instance, 4)
                        await asyncio.gather(*(self.deliver(*item) for item in deliveries))
                except Exception:
                    self.healthy = False
                    event("gateway_coordination_unavailable", level=logging.WARNING, instance_id=self.instance)
                    await self.close_all(1011)
                    await asyncio.sleep(1)
                await asyncio.sleep(POLL_SECONDS)
        finally:
            self.healthy = False
            await self.close_all(1001)

    async def close_all(self, code):
        entries = list(self.connections.values())
        self.connections.clear()
        await asyncio.gather(*(self.close(socket, code) for _, socket in entries))

    async def deliver(self, identity, dispatch_id, device_id, session):
        entry = self.connections.get(session)
        if entry is None:
            return
        connection, socket = entry
        loop = asyncio.get_running_loop()

        def sender(envelope, seconds_left):
            deadline = time.monotonic() + min(seconds_left, 0.75)

            async def write():
                remaining = deadline - time.monotonic()
                if remaining <= 0 or self.connections.get(session) is not entry:
                    raise TimeoutError()
                await asyncio.wait_for(socket.send_json(envelope), timeout=remaining)

            future = asyncio.run_coroutine_threadsafe(write(), loop)
            try:
                future.result(timeout=max(0, deadline - time.monotonic()))
            finally:
                future.cancel()

        try:
            if await asyncio.to_thread(pg_queue.offer, connection, identity, dispatch_id):
                sent = await asyncio.to_thread(pg_queue.send_offered, connection, identity, dispatch_id, sender)
                event("gateway_dispatch" if sent else "gateway_dispatch_fenced", instance_id=self.instance,
                      workflow_id=identity, dispatch_id=dispatch_id)
        except Exception:
            event("gateway_dispatch_uncertain", level=logging.WARNING, instance_id=self.instance, workflow_id=identity)
            self.connections.pop(session, None)
            await self.close(socket, 1011)

    async def accept(self, socket, device_id, token):
        connection = await asyncio.to_thread(pg_sessions.register, device_id, token, self.instance)
        if connection is None:
            event("agent_auth_or_route_rejected", level=logging.WARNING, instance_id=self.instance)
            await self.close(socket, 1008)
            return
        code = 1011
        try:
            await asyncio.to_thread(check_limit, "ws_device", device_id, settings.socket_rate)
            await socket.accept()
            self.connections[connection.session] = (connection, socket)
            event("agent_connected", instance_id=self.instance, session_id=connection.session, device_id=device_id)
            while True:
                raw = await asyncio.wait_for(socket.receive(), timeout=settings.socket_idle)
                if raw["type"] == "websocket.disconnect":
                    raise WebSocketDisconnect(raw["code"])
                data = raw.get("text")
                if data is None or len(data.encode()) > settings.socket_bytes:
                    code = 1003 if data is None else 1009
                    break
                await asyncio.to_thread(check_limit, "ws_message", device_id, settings.socket_message_rate)
                decoded = decode(data)
                if decoded.get("type") == "heartbeat":
                    if not await asyncio.to_thread(pg_sessions.touch, connection):
                        code = 1008
                        break
                else:
                    dispatch_id = decoded.get("request_id")
                    if isinstance(dispatch_id, str) and len(dispatch_id) == 36:
                        await asyncio.to_thread(pg_queue.receive_result, connection, dispatch_id, response(decoded))
        except WebSocketDisconnect:
            code = None
        except (HTTPException, ValueError, RecursionError):
            code = 1008
        except TimeoutError:
            code = 1001
        except Exception:
            event("agent_session_error", level=logging.WARNING, instance_id=self.instance, session_id=connection.session)
        finally:
            was_local = self.connections.pop(connection.session, None)
            if code is not None and (was_local or socket.application_state.name == "CONNECTING"):
                await self.close(socket, code)
            try:
                await asyncio.to_thread(pg_sessions.detach, connection)
            except Exception:
                event("agent_detach_deferred", level=logging.WARNING, instance_id=self.instance)
            event("agent_disconnected", instance_id=self.instance, session_id=connection.session, device_id=device_id)


gateway = Gateway(INSTANCE_ID)
