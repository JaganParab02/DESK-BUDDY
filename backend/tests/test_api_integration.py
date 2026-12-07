"""Run against a temporary SQLite DB; no real desktop or external LLM is contacted."""
from concurrent.futures import ThreadPoolExecutor
import pytest
from fastapi.testclient import TestClient

@pytest.fixture(scope="module")
def api(tmp_path_factory):
    pytest.importorskip("jose")
    pytest.importorskip("passlib")
    pytest.importorskip("sqlalchemy")
    from pytest import MonkeyPatch
    patch = MonkeyPatch()
    db_path = tmp_path_factory.mktemp("deskbuddy-test") / "test.db"
    patch.setenv("DATABASE_URL", f"sqlite:///{db_path}")
    patch.setenv("JWT_SECRET_KEY", "test-only-not-a-production-secret-1234567890")
    from main import app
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
