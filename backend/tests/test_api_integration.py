"""Run against a temporary SQLite DB; no real desktop or external LLM is contacted."""
from concurrent.futures import ThreadPoolExecutor
import pytest
from fastapi.testclient import TestClient

@pytest.fixture(scope="module")
def api(tmp_path_factory):
    pytest.importorskip("jwt")
    pytest.importorskip("passlib")
    pytest.importorskip("sqlalchemy")
    from pytest import MonkeyPatch
    patch = MonkeyPatch()
    db_path = tmp_path_factory.mktemp("deskbuddy-test") / "test.db"
    patch.setenv("DATABASE_URL", f"sqlite:///{db_path}")
    patch.setenv("JWT_SECRET_KEY", "test-only-not-a-production-secret-1234567890")
    from main import app
    import protection
    from dataclasses import replace
    patch.setattr(protection, "settings", replace(protection.settings, auth_rate=120))
    patch.setattr(protection, "ip_limiter", protection.RateLimiter(256))
    patch.setattr(protection, "identity_limiter", protection.RateLimiter(256))
    from inference_service import inference
    from schemas import WorkflowPlan
    async def fake_plan(text):
        return WorkflowPlan.model_validate({"steps":[{"action":"get_system_status"}, {"action":"open_app", "application":"chrome"}]})
    patch.setattr(inference, "plan", fake_plan)
    try:
        with TestClient(app) as client:
            yield client
    finally:
        patch.undo()


def register_login(client, name):
    response = client.post("/auth/register", json={"username":name,"email":f"{name}@example.com","password":"test-password-123"})
    assert response.status_code == 201, response.text
    response = client.post("/auth/login", data={"username":name,"password":"test-password-123"})
    assert response.status_code == 200, response.text
    return {"Authorization":"Bearer " + response.json()["access_token"]}


def test_web_policy_and_account_scope(api, monkeypatch):
    from dataclasses import replace
    import auth_routes

    assert api.get("/auth/policy").json() == {"registration_open": True}
    assert api.get("/auth/me").status_code == 401
    first = register_login(api, "webfirst")
    second = register_login(api, "websecond")
    for name, headers in (("webfirst", first), ("websecond", second)):
        assert api.get("/auth/me", headers=headers).json() == {"username": name}
    assert api.post("/auth/logout", headers=first).status_code == 204
    assert api.get("/auth/me", headers=first).status_code == 401
    assert api.get("/auth/me", headers=second).status_code == 200
    monkeypatch.setattr(auth_routes, "settings", replace(auth_routes.settings, registration_open=False))
    assert api.get("/auth/policy").json() == {"registration_open": False}
    assert api.post("/auth/register", json={"username": "closed", "email": "closed@example.com",
                                            "password": "test-password-123"}).status_code == 403


def test_full_api_flow(api):
    assert api.get("/health").status_code == 200
    owner = register_login(api,"owner")
    other = register_login(api,"other")
    created = api.post("/devices/register", headers=owner,json={"device_name":"Simulated desktop"})
    assert created.status_code == 201
    device_id, token = created.json()["device_id"], created.json()["device_token"]
    from database import SessionLocal
    from models import Device, CommandLog
    with SessionLocal() as db:
        device = db.query(Device).filter_by(device_id=device_id).one()
        assert device.device_token.startswith("sha256:") and device.device_token != token
    body = {"device_id":device_id,"command":{"action":"get_system_status"}}
    assert api.post("/command",json=body).status_code in (401,403)
    assert api.post("/command",headers=other,json=body).status_code == 403
    assert api.post("/command",headers=owner,json=body).status_code == 409
    with api.websocket_connect(f"/ws/agent/{device_id}",headers={"Authorization":f"Bearer {token}"}) as ws:
        ws.send_json({"type":"heartbeat"})
        with ThreadPoolExecutor(max_workers=1) as executor:
            future = executor.submit(api.post,"/command/natural",headers=owner,json={"device_id":device_id,"text":"Check system status then open Chrome"})
            for action in ("get_system_status","open_app"):
                command = ws.receive_json()
                assert command["action"] == action
                ws.send_json({"request_id":command["request_id"],"status":"success","data":"simulated"})
            response = future.result(timeout=5)
            assert response.status_code == 200, response.text
            assert response.json()["status"] == "success"
            assert len(response.json()["steps"]) == 2
    with SessionLocal() as db:
        records = db.query(CommandLog).filter_by(device_id=device_id).all()
        assert len(records) == 2 and all(record.status == "success" for record in records)
        assert all("simulated" not in record.response_data for record in records)


def enroll(client, name):
    headers = register_login(client, name)
    device = client.post("/devices/register", headers=headers, json={"device_name": "Test PC"}).json()
    return headers, device["device_id"], {"Authorization": "Bearer " + device["device_token"]}


def test_concurrent_retry_history_and_privacy(api, monkeypatch, caplog):
    from inference_service import inference
    from schemas import WorkflowPlan
    from database import SessionLocal
    from models import Workflow, WorkflowStep
    owner, device, agent = enroll(api, "retry")
    other, second_device, second_agent = enroll(api, "independent")
    key = {"Idempotency-Key": "private-key-sentinel"}
    body = {"device_id": device, "text": "private-prompt-sentinel"}
    calls = []

    async def plan(text):
        calls.append(text)
        return WorkflowPlan.model_validate({"steps": [{"action": "search_file", "query": "private-query-sentinel"}]})

    monkeypatch.setattr(inference, "plan", plan)
    with api.websocket_connect(f"/ws/agent/{device}", headers=agent) as ws, ThreadPoolExecutor(2) as executor:
        first = executor.submit(api.post, "/command/natural", headers=owner | key, json=body)
        command = ws.receive_json()
        duplicate = api.post("/command/natural", headers=owner | key, json=body).json()
        identity = duplicate["workflow_id"]
        assert duplicate["workflow_status"] == "running"
        assert api.post("/command/natural", headers=owner | key, json=body | {"continue_on_error": True}).status_code == 409
        response = {"request_id": command["request_id"], "status": "success", "data": "private-result-sentinel"}
        ws.send_json(response)
        assert first.result(timeout=5).json()["workflow_status"] == "succeeded"
        ws.send_json(response)

    assert calls == [body["text"]]
    replay = api.post("/command/natural", headers=owner | key, json=body).json()
    assert replay == {"workflow_id": identity, "workflow_status": "succeeded"}
    assert api.get(f"/workflows/{identity}", headers=other).status_code == 404
    assert api.get("/workflows", headers=other, params={"device_id": device}).status_code == 404
    assert api.get("/workflows", headers=other).json() == []
    for params in ({"limit": 101}, {"offset": -1}, {"status": "invalid"}):
        assert api.get("/workflows", headers=owner, params=params).status_code == 422
    detail = api.get(f"/workflows/{identity}", headers=owner).json()
    assert detail["steps"][0]["action"] == "search_file"
    rows = api.get("/workflows", headers=owner, params={"status": "succeeded", "limit": 1}).json()
    assert [row["id"] for row in rows] == [identity]
    with SessionLocal() as db:
        flow = db.get(Workflow, identity)
        step = db.query(WorkflowStep).filter_by(workflow_id=identity).one()
        assert step.request_id == command["request_id"]
        persisted = repr(vars(flow)) + repr(vars(step))
    for secret in (body["text"], key["Idempotency-Key"], command["query"], response["data"], agent["Authorization"][7:]):
        assert secret not in caplog.text + persisted + repr(detail)
    with api.websocket_connect(f"/ws/agent/{second_device}", headers=second_agent) as ws, ThreadPoolExecutor(1) as executor:
        first = executor.submit(api.post, "/command/natural", headers=other | key, json=body | {"device_id": second_device})
        command = ws.receive_json()
        ws.send_json({"request_id": command["request_id"], "status": "success"})
        assert first.result(timeout=5).json()["workflow_id"] != identity


@pytest.mark.parametrize("outcome,policy,expected", [
    ("error", False, ["failed", "skipped"]), ("error", True, ["failed", "succeeded"]),
    ("denied", True, ["denied", "skipped"]), ("timeout", True, ["outcome_unknown", "skipped"]),
    ("malformed", True, ["outcome_unknown", "skipped"]), ("disconnect", True, ["outcome_unknown", "skipped"]),
])
def test_durable_stop_policy(api, outcome, policy, expected):
    owner, device, agent = enroll(api, outcome + str(policy))
    with ThreadPoolExecutor(1) as executor:
        with api.websocket_connect(f"/ws/agent/{device}", headers=agent) as ws:
            future = executor.submit(api.post, "/command/natural", headers=owner,
                                     json={"device_id": device, "text": "test", "continue_on_error": policy})
            command = ws.receive_json()
            if outcome != "disconnect":
                ws.send_json({"request_id": command["request_id"], "status": outcome})
                if expected[1] == "succeeded":
                    ws.send_json({"request_id": ws.receive_json()["request_id"], "status": "success"})
                future.result(timeout=5)
        result = future.result(timeout=5).json()
    assert result["workflow_status"] == expected[0]
    detail = api.get("/workflows/" + result["workflow_id"], headers=owner).json()
    assert [(s["sequence"], s["status"]) for s in detail["steps"]] == list(enumerate(expected, 1))


def test_invalid_plan_and_final_write_failure(api, monkeypatch):
    import workflow_store as store
    from inference_service import inference
    owner, device, agent = enroll(api, "invalidplan")
    async def invalid(text):
        return {"steps": [{"action": "invalid"}]}
    monkeypatch.setattr(inference, "plan", invalid)
    with api.websocket_connect(f"/ws/agent/{device}", headers=agent) as ws, ThreadPoolExecutor(1) as executor:
        keyed = owner | {"Idempotency-Key": "same-key"}
        body = {"device_id": device, "text": "test"}
        failure = api.post("/command/natural", headers=keyed, json=body)
        assert failure.status_code == 422
        detail = api.get("/workflows/" + failure.headers["X-Workflow-ID"], headers=owner).json()
        assert detail["status"] == "failed" and not detail["steps"]
        assert api.post("/command/natural", headers=keyed, json=body).json()["workflow_status"] == "failed"
        def unavailable(*args):
            raise RuntimeError("simulated commit failure")
        monkeypatch.setattr(store, "finish", unavailable)
        body = {"device_id": device, "command": {"action": "get_system_status"}}
        request = executor.submit(api.post, "/command", headers=keyed, json=body)
        ws.send_json({"request_id": ws.receive_json()["request_id"], "status": "success"})
        assert request.result(timeout=5).status_code == 503
        assert api.post("/command", headers=keyed, json=body).json()["workflow_status"] == "outcome_unknown"



def test_structured_submission(api):
    owner, device, agent = enroll(api, "structured")
    body = {"device_id": device, "command": {"action": "get_system_status"}}
    for key in ("bad key", "x"*129):
        assert api.post("/command", headers=owner | {"Idempotency-Key": key}, json=body).status_code == 422
    with api.websocket_connect(f"/ws/agent/{device}", headers=agent) as ws, ThreadPoolExecutor(1) as executor:
        ids = []
        for _ in range(2):
            future = executor.submit(api.post, "/command", headers=owner, json=body)
            cmd = ws.receive_json()
            ws.send_json({"request_id": cmd["request_id"], "status": "success", "data": 17})
            result = future.result(timeout=5).json()
            assert result["status"] == "success" and result["data"] == 17
            detail = api.get("/workflows/" + result["workflow_id"], headers=owner).json()
            assert detail["status"] == "succeeded" and detail["steps"][0]["status"] == "succeeded"
            ids.append(detail["id"])
        assert ids[0] != ids[1]
