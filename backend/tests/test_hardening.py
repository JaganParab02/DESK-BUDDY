"""Exercise v2.3 protections without external services or desktop actions."""
import asyncio
import io
import json
import logging
from concurrent.futures import ThreadPoolExecutor
from dataclasses import replace
from datetime import timedelta

import pytest
from starlette.testclient import WebSocketDenialResponse
from starlette.websockets import WebSocketDisconnect

from test_api_integration import api, enroll, register_login


def test_jwt_validation_and_logout(api):
    import jwt
    from auth import SECRET_KEY, create_access_token
    from database import SessionLocal
    from models import User

    first = register_login(api, "jwt-owner")
    login = {"username": "jwt-owner", "password": "test-password-123"}
    second = {"Authorization": "Bearer " + api.post("/auth/login", data=login).json()["access_token"]}
    with SessionLocal() as db:
        user = db.query(User).filter_by(username="jwt-owner").one()
    expired = create_access_token(user.id, user.token_version, timedelta(seconds=-1))
    claims = jwt.decode(first["Authorization"].split()[1], SECRET_KEY, algorithms=["HS256"],
                        audience="deskbuddy-api")
    missing = dict(claims)
    del missing["exp"]
    for token in (expired, "malformed", jwt.encode(missing, SECRET_KEY, algorithm="HS256"),
                  jwt.encode({**claims, "aud": "other"}, SECRET_KEY, algorithm="HS256"),
                  jwt.encode(claims, "x" * 64, algorithm="HS512")):
        rejected = api.get("/devices", headers={"Authorization": f"Bearer {token}"})
        assert rejected.status_code == 401
        assert rejected.headers["WWW-Authenticate"] == "Bearer"
    assert api.post("/auth/logout", headers=first).status_code == 204
    assert api.get("/devices", headers=first).status_code == 401
    assert api.get("/devices", headers=second).status_code == 401
    issued = api.post("/auth/login", data=login).json()["access_token"]
    assert api.get("/devices", headers={"Authorization": f"Bearer {issued}"}).status_code == 200


def test_owner_rotation_revocation_and_durable_unknown(api):
    owner, device, original = enroll(api, "device-owner")
    stranger = register_login(api, "device-stranger")
    path = f"/devices/{device}"
    ws_path = f"/ws/agent/{device}"
    listing = api.get("/devices?limit=1", headers=owner).json()["items"]
    assert listing[0]["device_id"] == device
    assert "device_token" not in listing[0]
    assert api.get("/devices", headers=stranger).json()["items"] == []
    assert api.post(path + "/rotate", headers=stranger).status_code == 404
    assert api.delete(path, headers=stranger).status_code == 404

    with api.websocket_connect(ws_path, headers=original) as old:
        with pytest.raises(WebSocketDisconnect):
            with api.websocket_connect(ws_path, headers=original):
                pytest.fail("Duplicate accepted")
        rotated = api.post(path + "/rotate", headers=owner)
        assert rotated.status_code == 200
        with pytest.raises(WebSocketDisconnect) as disconnected:
            old.receive_json()
        assert disconnected.value.code == 1008
    with pytest.raises(WebSocketDisconnect):
        with api.websocket_connect(ws_path, headers=original):
            pytest.fail("Old credential accepted")

    current = {"Authorization": "Bearer " + rotated.json()["device_token"]}
    with api.websocket_connect(ws_path, headers=current) as session, ThreadPoolExecutor(1) as pool:
        request = pool.submit(api.post, "/command/natural", headers=owner,
                              json={"device_id": device, "text": "test workflow", "continue_on_error": True})
        assert session.receive_json()["action"] == "get_system_status"
        assert api.delete(path, headers=owner).status_code == 204
        with pytest.raises(WebSocketDisconnect):
            session.receive_json()
        result = request.result(timeout=5).json()
    assert result["workflow_status"] == "outcome_unknown"
    history = api.get("/workflows/" + result["workflow_id"], headers=owner).json()
    assert [step["status"] for step in history["steps"]] == ["outcome_unknown", "skipped"]
    assert api.delete(path, headers=owner).status_code == 204
    assert api.post(path + "/rotate", headers=owner).status_code == 409
    assert api.get("/devices", headers=owner).json()["items"][0]["status"] == "revoked"
    with pytest.raises(WebSocketDisconnect):
        with api.websocket_connect(ws_path, headers=current):
            pytest.fail("Revoked credential accepted")


def test_concurrent_rotation_cannot_reinstall_old_credential(api):
    owner, device, original = enroll(api, "rotation-race")
    with api.websocket_connect(f"/ws/agent/{device}", headers=original) as old, ThreadPoolExecutor(2) as pool:
        rotated = pool.submit(api.post, f"/devices/{device}/rotate", headers=owner)
        revoked = pool.submit(api.delete, f"/devices/{device}", headers=owner)
        rotation = rotated.result(timeout=5)
        assert rotation.status_code in {200, 409}
        assert revoked.result(timeout=5).status_code == 204
        with pytest.raises(WebSocketDisconnect):
            old.receive_json()
    if rotation.status_code == 200:
        credential = {"Authorization": "Bearer " + rotation.json()["device_token"]}
        with pytest.raises(WebSocketDisconnect):
            with api.websocket_connect(f"/ws/agent/{device}", headers=credential):
                pytest.fail("Concurrent rotation bypassed revocation")


def test_rate_limits_and_forwarded_headers(api, monkeypatch):
    import protection
    import auth_routes
    import command_routes

    owner, device, agent = enroll(api, "limits")
    monkeypatch.setattr(protection, "ip_limiter", protection.RateLimiter(32))
    monkeypatch.setattr(protection, "identity_limiter", protection.RateLimiter(32))
    monkeypatch.setattr(protection, "settings", replace(protection.settings, auth_rate=2, socket_rate=1))
    for attempt in range(2):
        denied = api.post("/auth/login", headers={"X-Forwarded-For": f"192.0.2.{attempt}"},
                          data={"username": f"missing-{attempt}", "password": "fake-password"})
        assert denied.status_code == 401
    limited = api.post("/auth/login", headers={"X-Forwarded-For": "192.0.2.9"},
                       data={"username": "missing", "password": "fake-password"})
    assert limited.status_code == 429
    assert int(limited.headers["Retry-After"]) > 0

    monkeypatch.setattr(protection, "ip_limiter", protection.RateLimiter(32))
    monkeypatch.setattr(protection, "settings", replace(protection.settings, auth_rate=10))
    monkeypatch.setattr(auth_routes, "settings", replace(auth_routes.settings, auth_account_rate=1))
    assert api.post("/auth/login", data={"username": "limits", "password": "incorrect"}).status_code == 401
    assert api.post("/auth/login", data={"username": "limits@example.com", "password": "incorrect"}).status_code == 429

    with api.websocket_connect(f"/ws/agent/{device}", headers=agent):
        with pytest.raises(WebSocketDenialResponse) as upgrade:
            with api.websocket_connect(f"/ws/agent/{device}", headers=agent):
                pytest.fail("Upgrade exceeded the IP quota")
        assert upgrade.value.status_code == 429
        assert "Retry-After" in upgrade.value.headers

    monkeypatch.setattr(command_routes, "settings", replace(command_routes.settings, device_rate=1))
    command = {"device_id": device, "command": {"action": "get_system_status"}}
    assert api.post("/command", headers=owner, json=command).status_code == 409
    assert api.post("/command", headers=owner, json=command).status_code == 429


def test_bounded_rate_table_expires(monkeypatch):
    import protection

    monkeypatch.setattr(protection.time, "monotonic", lambda: 100)
    limiter = protection.RateLimiter(2)
    assert limiter.retry_after("ip", "a", 1) is None
    assert limiter.retry_after("ip", "b", 2) is None
    assert limiter.retry_after("ip", "a", 1) == 60
    assert limiter.retry_after("ip", "c", 1) == 60
    assert len(limiter.entries) == 2
    assert limiter.retry_after("ip", "b", 2) is None
    monkeypatch.setattr(protection.time, "monotonic", lambda: 161)
    assert limiter.retry_after("ip", "c", 1) is None
    assert len(limiter.entries) == 1


def test_body_and_message_limits(api, monkeypatch):
    import command_routes
    import protection

    _, device, agent = enroll(api, "size-limits")
    monkeypatch.setattr(protection, "settings", replace(protection.settings, body_bytes=1024))
    assert api.post("/auth/register", content=b"x" * 1025).status_code == 413
    assert api.post("/auth/register", content=iter([b"x" * 800, b"x" * 300])).status_code == 413
    assert api.post("/auth/register", content=b"x", headers={"Content-Encoding": "gzip"}).status_code == 415
    monkeypatch.setattr(command_routes, "settings", replace(command_routes.settings, socket_bytes=1024))
    with api.websocket_connect(f"/ws/agent/{device}", headers=agent) as ws:
        ws.send_text("é" * 513)
        with pytest.raises(WebSocketDisconnect) as closed:
            ws.receive_json()
        assert closed.value.code == 1009


def test_readiness_and_metrics(api, monkeypatch):
    import main

    assert api.get("/health/live").json() == {"status": "ok"}
    assert api.get("/health/ready").json() == {"status": "ready"}
    assert api.get("/ops/metrics").status_code == 401
    owner = register_login(api, "metrics-owner")
    response = api.get("/ops/metrics", headers=owner)
    assert response.status_code == 200
    assert response.json()["requests_ok"] > 0

    class Unavailable:
        def connect(self):
            raise RuntimeError("private database detail")

    with monkeypatch.context() as patch:
        patch.setattr(main, "engine", Unavailable())
        failed = api.get("/health/ready")
        assert failed.status_code == 503
        assert failed.json() == {"status": "unavailable"}
        assert api.get("/health/live").status_code == 200
    monkeypatch.setattr(main.app.state, "ready", False)
    assert api.get("/health/ready").status_code == 503


def test_logging_has_correlation_and_redacts_input(api, monkeypatch):
    from inference_service import inference
    from logger import EventFormatter, logger

    owner, device, agent = enroll(api, "log-owner")
    private = "private-payload-tag"
    stream = io.StringIO()
    handler = logging.StreamHandler(stream)
    handler.setFormatter(EventFormatter())
    logger.addHandler(handler)

    async def failing_provider(prompt):
        raise RuntimeError(prompt)

    try:
        monkeypatch.setattr(inference, "plan", failing_provider)
        invalid = api.post("/command", headers={**owner, "X-Request-ID": private}, json={private: private})
        assert invalid.status_code == 422
        assert private not in invalid.text
        failed_login = api.post("/auth/login", data={"username": "log-owner", "password": private})
        assert failed_login.status_code == 401
        with api.websocket_connect(f"/ws/agent/{device}", headers=agent):
            failed_plan = api.post("/command/natural", headers=owner, json={"device_id": device, "text": private})
        assert failed_plan.status_code == 502
    finally:
        logger.removeHandler(handler)
    logged = stream.getvalue()
    assert private not in logged
    assert owner["Authorization"].split()[1] not in logged
    assert agent["Authorization"].split()[1] not in logged
    records = [json.loads(line) for line in logged.splitlines()]
    assert any(record["event"] == "login_failed" for record in records)
    assert any(record["request_id"] == invalid.headers["X-Request-ID"] for record in records)
    assert any(record.get("workflow_id") == failed_plan.headers["X-Workflow-ID"] for record in records)
    assert all(record.get("route") is None or private not in record["route"] for record in records)


def test_production_configuration(api, monkeypatch, tmp_path):
    import secrets
    import protection
    from config import load_settings

    monkeypatch.setenv("DESKBUDDY_MODE", "production")
    monkeypatch.setenv("JWT_SECRET_KEY", secrets.token_urlsafe(48))
    monkeypatch.setenv("ALLOWED_HOSTS", "deskbuddy.example.test")
    monkeypatch.setenv("TRUSTED_PROXY_IPS", "127.0.0.1")
    monkeypatch.setenv("DATABASE_URL", f"sqlite:///{tmp_path / 'db.sqlite'}")
    monkeypatch.delenv("REGISTRATION_OPEN", raising=False)
    monkeypatch.setenv("CORS_ORIGINS", "https://client.example.test")
    hardened = load_settings()
    assert hardened.production and not hardened.registration_open
    for key, value in (("JWT_SECRET_KEY", "bad"), ("ALLOWED_HOSTS", "*"), ("TRUSTED_PROXY_IPS", "*"),
                       ("CORS_ORIGINS", "http://insecure.example.test"), ("HTTP_MAX_BODY_BYTES", "0"),
                       ("DATABASE_URL", "sqlite:///relative.db")):
        with monkeypatch.context() as patch:
            patch.setenv(key, value)
            with pytest.raises(RuntimeError, match=key):
                load_settings()
    monkeypatch.setattr(protection, "settings", hardened)
    assert api.get("/health/live", headers={"X-Forwarded-Proto": "https"}).status_code == 400


def test_request_body_deadline(api, monkeypatch):
    import protection

    monkeypatch.setattr(protection, "settings", replace(protection.settings, body_seconds=0.01))
    sent = []

    async def endpoint(*args):
        pytest.fail("Slow body reached the application")

    async def wait_for_body():
        await asyncio.sleep(1)

    async def send(message):
        sent.append(message)

    scope = {"type": "http", "headers": [], "scheme": "http", "path": "/test", "client": ("fixture", 0)}
    asyncio.run(protection.RequestProtection(endpoint)(scope, wait_for_body, send))
    assert sent[0]["status"] == 408


def test_transport_admission_bounds_concurrent_requests(api, monkeypatch):
    import protection

    monkeypatch.setattr(protection, "settings", replace(protection.settings, http_concurrency=1))
    monkeypatch.setattr(protection, "ip_limiter", protection.RateLimiter(16))

    async def exercise():
        started, finish = asyncio.Event(), asyncio.Event()
        statuses = []

        async def endpoint(scope, receive, send):
            started.set()
            await finish.wait()
            await send({"type": "http.response.start", "status": 204, "headers": []})

        async def receive():
            return {"type": "http.request", "body": b"", "more_body": False}

        async def send(message):
            if message["type"] == "http.response.start":
                statuses.append(message["status"])

        scope = {"type": "http", "headers": [], "scheme": "http", "path": "/test", "client": ("fixture", 0)}
        guarded = protection.RequestProtection(endpoint)
        first = asyncio.create_task(guarded(scope.copy(), receive, send))
        await started.wait()
        await guarded(scope.copy(), receive, send)
        finish.set()
        await first
        await guarded(scope.copy(), receive, send)
        assert statuses == [503, 204, 204]

    asyncio.run(exercise())


def test_expired_device_session_cannot_dispatch():
    import time
    from websocket_manager import ConnectionManager

    class Socket:
        async def accept(self):
            pass

        async def send_json(self, command):
            pytest.fail("Action dispatched after session expiry")

    async def exercise():
        manager = ConnectionManager()
        socket = Socket()
        assert await manager.connect(socket, "DEV_EXPIRED")
        manager._deadlines["DEV_EXPIRED"] = time.monotonic() - 1
        result = await manager.send_command_and_wait(
            "DEV_EXPIRED", {"action": "get_system_status"}, expected_session=socket)
        assert result["status"] == "unknown"
        assert manager.pending_requests == {}

    asyncio.run(exercise())
