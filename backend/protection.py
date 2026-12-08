"""Single-process request admission, correlation, and aggregate metrics."""
import asyncio
import logging
import math
import time
from collections import OrderedDict
from threading import Lock
from uuid import uuid4

from fastapi import HTTPException
from sqlalchemy.exc import SQLAlchemyError
from starlette.datastructures import Headers, MutableHeaders
from starlette.responses import JSONResponse

from config import settings
from logger import event, request_id
import database


class RateLimiter:
    def __init__(self, capacity, window=60):
        self.capacity = capacity
        self.window = window
        self.entries = OrderedDict()
        self.lock = Lock()

    def retry_after(self, scope, key, limit):
        with self.lock:
            now = time.monotonic()
            while self.entries:
                first = next(iter(self.entries))
                if self.entries[first][0] > now:
                    break
                self.entries.popitem(last=False)
            identity = (scope, key)
            entry = self.entries.get(identity)
            if entry is None:
                if len(self.entries) >= self.capacity:
                    return max(1, math.ceil(next(iter(self.entries.values()))[0] - now))
                entry = [now + self.window, 0]
                self.entries[identity] = entry
            if entry[1] >= limit:
                return max(1, math.ceil(entry[0] - now))
            entry[1] += 1
            return None


ip_limiter = RateLimiter(settings.limiter_keys, settings.rate_window)
identity_limiter = RateLimiter(settings.limiter_keys, settings.rate_window)
metrics = {
    "requests_ok": 0, "requests_failed": 0, "request_duration_ms_total": 0,
    "rate_limited": 0, "active_workflows": 0, "command_failures": 0,
}
metrics_lock = Lock()


def count(metric, value=1):
    with metrics_lock:
        metrics[metric] += value
        return metrics[metric]


def snapshot():
    with metrics_lock:
        return dict(metrics)


def retry_after(limiter, scope, key, limit):
    if database.distributed():
        from pg_rate import retry_after as shared_retry
        try:
            wait = shared_retry(scope, key, limit)
        except SQLAlchemyError:
            raise HTTPException(503, "Rate limit coordination unavailable", headers={"Retry-After": "1"}) from None
    else:
        wait = limiter.retry_after(scope, key, limit)
    if wait is not None:
        total = count("rate_limited")
        if total % 64 == 1:
            event("rate_limited", level=logging.WARNING, scope=scope, violations=total)
    return wait


async def ip_quota(scope, ip, limit):
    if database.distributed():
        return await asyncio.to_thread(retry_after, ip_limiter, scope, ip, limit)
    return retry_after(ip_limiter, scope, ip, limit)


def check_limit(scope, key, limit):
    wait = retry_after(identity_limiter, scope, key, limit)
    if wait is not None:
        raise HTTPException(429, "Too many requests", headers={"Retry-After": str(wait)})


class RequestProtection:
    def __init__(self, app):
        self.app = app
        self.in_flight = 0
        self.sockets = 0

    async def __call__(self, scope, receive, send):
        if scope["type"] not in {"http", "websocket"}:
            await self.app(scope, receive, send)
            return
        identifier = uuid4().hex
        context = request_id.set(identifier)
        started = time.monotonic()
        status = 500
        response_started = False
        admitted = False
        peer = scope.get("client")
        ip = peer[0] if peer else "unknown"
        headers = Headers(scope=scope)

        async def respond(message):
            nonlocal status, response_started
            if message["type"] == "http.response.start":
                response_started = True
                status = message["status"]
                output = MutableHeaders(scope=message)
                output["X-Request-ID"] = identifier
                output["X-Content-Type-Options"] = "nosniff"
                output["X-Frame-Options"] = "DENY"
                output["Referrer-Policy"] = "no-referrer"
                output.setdefault("Cache-Control", "no-store")
            await send(message)

        async def reject(code, detail, retry=None):
            error_headers = {"Retry-After": str(retry)} if retry else {}
            origin = headers.get("origin")
            if origin in settings.origins:
                error_headers.update({"Access-Control-Allow-Origin": origin, "Vary": "Origin",
                                      "Access-Control-Expose-Headers": "X-Request-ID, Retry-After"})
            response = JSONResponse({"detail": detail}, code,
                                    headers=error_headers)
            await response(scope, receive, respond)

        try:
            if scope["type"] == "websocket":
                if self.sockets >= settings.socket_capacity:
                    await send({"type": "websocket.close", "code": 1013})
                    return
                self.sockets += 1
                try:
                    wait = await ip_quota("ws_ip", ip, settings.socket_rate)
                except HTTPException:
                    self.sockets -= 1
                    await send({"type": "websocket.close", "code": 1013})
                    return
                except BaseException:
                    self.sockets -= 1
                    raise
                if wait is not None or (settings.production and scope["scheme"] != "wss"):
                    self.sockets -= 1
                    if wait is not None and "websocket.http.response" in scope.get("extensions", {}):
                        await send({"type": "websocket.http.response.start", "status": 429,
                                    "headers": [(b"retry-after", str(wait).encode())]})
                        await send({"type": "websocket.http.response.body", "body": b""})
                    else:
                        await send({"type": "websocket.close", "code": 1008})
                    return
                try:
                    await self.app(scope, receive, send)
                except Exception:
                    event("websocket_exception", level=logging.ERROR)
                    await send({"type": "websocket.close", "code": 1011})
                finally:
                    self.sockets -= 1
                return

            path = scope["path"]
            if settings.production and scope["scheme"] != "https":
                await reject(400, "HTTPS required")
                return
            if self.in_flight >= settings.http_concurrency:
                await reject(503, "Server busy", 1)
                return
            self.in_flight += 1
            admitted = True
            try:
                # Liveness remains reachable while PostgreSQL is unavailable.
                wait = None if database.distributed() and path == "/health/live" else await ip_quota(
                    "api_ip", ip, settings.api_rate)
                if wait is None and path.rstrip("/") in {"/auth/login", "/auth/register"}:
                    wait = await ip_quota("auth_ip", ip, settings.auth_rate)
            except HTTPException as error:
                await reject(error.status_code, error.detail, 1)
                return
            if wait is not None:
                await reject(429, "Too many requests", wait)
                return
            lengths = headers.getlist("content-length")
            if lengths and (len(lengths) != 1 or not lengths[0].isascii()
                            or not lengths[0].isdigit() or len(lengths[0]) > 18):
                await reject(400, "Invalid content length")
                return
            if lengths and int(lengths[0]) > settings.body_bytes:
                await reject(413, "Request body too large")
                return
            if headers.get("content-encoding", "identity").lower() != "identity":
                await reject(415, "Unsupported content encoding")
                return
            body = bytearray()
            try:
                async with asyncio.timeout(settings.body_seconds):
                    while True:
                        message = await receive()
                        if message["type"] == "http.disconnect":
                            return
                        chunk = message.get("body", b"")
                        if len(body) + len(chunk) > settings.body_bytes:
                            await reject(413, "Request body too large")
                            return
                        body.extend(chunk)
                        if not message.get("more_body", False):
                            break
            except TimeoutError:
                await reject(408, "Request body timed out")
                return
            first = True

            async def replay():
                nonlocal first
                if first:
                    first = False
                    return {"type": "http.request", "body": bytes(body), "more_body": False}
                return await receive()

            try:
                await self.app(scope, replay, respond)
            except Exception:
                event("request_exception", level=logging.ERROR)
                if not response_started:
                    await reject(500, "Internal server error")
        finally:
            if admitted:
                self.in_flight -= 1
            if scope["type"] == "http":
                elapsed = round((time.monotonic() - started) * 1000)
                count("requests_ok" if status < 400 else "requests_failed")
                count("request_duration_ms_total", elapsed)
                route = getattr(scope.get("route"), "path", None)
                if status != 429:
                    event("http_request", route=route, status=status, duration_ms=elapsed)
            request_id.reset(context)
