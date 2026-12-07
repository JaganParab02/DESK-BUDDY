import asyncio
import json
import pytest
from pydantic import ValidationError
from schemas import WorkflowPlan, APICommandRequest, UserCreate
from ai.command_validator import validate_llm_json
from ai.exceptions import AIEngineError
from device_credentials import create_device_token, hash_device_token, verify_device_token
from websocket_manager import ConnectionManager
from workflow_service import execute_workflow

@pytest.mark.parametrize("payload", [
    {"steps": []}, {"steps": [None]}, {"steps": ["open_app"]},
    {"steps": [{"action": "open_app", "application": "arbitrary.exe"}]},
    {"steps": [{"action": "run_shell", "command": "echo test"}]},
    {"steps": [{"action": "search_file", "query": 123}]},
    {"steps": [{"action": "search_file", "query": "  "}]},
    {"steps": [{"action": "get_system_status", "extra": 1}]},
    {"steps": [{"action": "get_system_status"}] * 6},
    {"steps": [{"action": "take_screenshot"}], "extra": True},
])
def test_invalid_plans(payload):
    with pytest.raises(AIEngineError):
        validate_llm_json(json.dumps(payload))

@pytest.mark.parametrize("raw", ["not-json", "[1,2,3]", "{}", None])
def test_invalid_json(raw):
    with pytest.raises(AIEngineError):
        validate_llm_json(raw)

def test_valid_plan_and_rest_share_schema():
    payload = validate_llm_json('```json\n{"steps":[{"action":"open_app","application":"chrome"}]}\n```')
    command = APICommandRequest.model_validate({"device_id": "DEV_TEST", "command": payload["steps"][0]})
    assert command.command.model_dump() == payload["steps"][0]
    with pytest.raises(ValidationError):
        APICommandRequest.model_validate({"device_id":"DEV_TEST", "command":{"action":"open_app","application":"unknown"}})

def test_password_byte_limit():
    with pytest.raises(ValidationError):
        UserCreate(username="test", email="test@example.com", password="é" * 40)

def test_device_tokens():
    token = create_device_token()
    digest = hash_device_token(token)
    assert token != digest
    assert verify_device_token(token, digest)
    assert not verify_device_token("wrong", digest)
    assert not verify_device_token(token, token)

class FakeSocket:
    def __init__(self):
        self.sent = asyncio.Queue()
        self.closed = None
    async def accept(self):
        pass
    async def close(self, code):
        self.closed = code
    async def send_json(self, data):
        await self.sent.put(data)


def test_concurrent_and_cross_device_response():
    async def scenario():
        manager = ConnectionManager()
        a, b = FakeSocket(), FakeSocket()
        assert await manager.connect(a, "A")
        assert await manager.connect(b, "B")
        t1 = asyncio.create_task(manager.send_command_and_wait("A", {"action":"get_system_status"}))
        t2 = asyncio.create_task(manager.send_command_and_wait("A", {"action":"get_system_status"}))
        c1, c2 = await a.sent.get(), await a.sent.get()
        assert c1["request_id"] != c2["request_id"]
        assert not manager.receive_response("B", b, {"request_id":c1["request_id"], "status":"success"})
        assert manager.receive_response("A", a, {"request_id":c2["request_id"], "status":"success", "data":2})
        assert manager.receive_response("A", a, {"request_id":c1["request_id"], "status":"success", "data":1})
        assert (await t1)["data"] == 1
        assert (await t2)["data"] == 2
        assert not manager.pending_requests
    asyncio.run(scenario())


def test_timeout_cleanup_and_late_response():
    async def scenario():
        manager, socket = ConnectionManager(), FakeSocket()
        await manager.connect(socket, "A")
        task = asyncio.create_task(manager.send_command_and_wait("A", {"action":"get_system_status"}, timeout=.03))
        cmd = await socket.sent.get()
        assert (await task)["status"] == "timeout"
        assert not manager.receive_response("A", socket, {"request_id":cmd["request_id"], "status":"success"})
        assert not manager.pending_requests and not manager._device_counts
    asyncio.run(scenario())


def test_disconnect_and_duplicate_session():
    async def scenario():
        manager, a, duplicate = ConnectionManager(), FakeSocket(), FakeSocket()
        await manager.connect(a, "A")
        assert not await manager.connect(duplicate, "A")
        assert duplicate.closed == 1008
        assert not manager.disconnect("A", duplicate)
        task = asyncio.create_task(manager.send_command_and_wait("A", {"action":"get_system_status"}))
        await a.sent.get()
        assert manager.disconnect("A", a)
        assert (await asyncio.wait_for(task, .2))["status"] == "unknown"
        assert not manager.pending_requests
    asyncio.run(scenario())


def test_capacity_limit():
    async def scenario():
        manager, a = ConnectionManager(max_per_device=1), FakeSocket()
        await manager.connect(a, "A")
        task = asyncio.create_task(manager.send_command_and_wait("A", {"action":"get_system_status"}))
        cmd = await a.sent.get()
        assert (await manager.send_command_and_wait("A", {"action":"get_system_status"}))["status"] == "error"
        manager.receive_response("A", a, {"request_id":cmd["request_id"], "status":"success"})
        await task
    asyncio.run(scenario())


def test_cancellation_cleanup():
    async def scenario():
        manager, a = ConnectionManager(), FakeSocket()
        await manager.connect(a, "A")
        task = asyncio.create_task(manager.send_command_and_wait("A", {"action":"get_system_status"}))
        await a.sent.get()
        task.cancel()
        with pytest.raises(asyncio.CancelledError):
            await task
        assert not manager.pending_requests and not manager._device_counts
    asyncio.run(scenario())

@pytest.mark.parametrize("first,continue_on_error,expected", [
    ("success", False, ["success", "success"]),
    ("error", False, ["error", "skipped"]),
    ("error", True, ["error", "success"]),
    ("timeout", True, ["timeout", "skipped"]),
    ("unknown", True, ["unknown", "skipped"]),
    ("denied", True, ["denied", "skipped"]),
])
def test_workflow_stop_policy(first, continue_on_error, expected):
    plan = WorkflowPlan.model_validate({"steps": [{"action":"get_system_status"}, {"action":"open_app", "application":"chrome"}]})
    calls = []
    async def run(command):
        calls.append(command)
        return {"status": first if len(calls)==1 else "success"}
    result = asyncio.run(execute_workflow(plan, run, continue_on_error))
    assert [s["status"] for s in result["steps"]] == expected
    assert len(calls) == (1 if expected[-1] == "skipped" else 2)


def test_local_to_cloud_fallback_requires_opt_in(monkeypatch):
    from ai.llm_manager import LLMManager
    from ai.exceptions import ProviderConnectionError
    monkeypatch.setenv("DEFAULT_PROVIDER", "ollama")
    monkeypatch.setenv("FALLBACK_PROVIDER", "groq")
    monkeypatch.setenv("ALLOW_CLOUD_FALLBACK", "false")
    class Failing:
        def generate(self, *args):
            raise ProviderConnectionError("offline")
    class Working:
        def generate(self, *args):
            return "ok"
    manager = LLMManager()
    manager._instances = {"ollama": Failing(), "groq": Working()}
    with pytest.raises(ProviderConnectionError):
        manager.generate_response("system", "private prompt")
    monkeypatch.setenv("ALLOW_CLOUD_FALLBACK", "true")
    assert manager.generate_response("system", "prompt") == "ok"


def test_agent_protocol(monkeypatch):
    import importlib.util
    import pathlib
    import time
    path = pathlib.Path(__file__).resolve().parents[2] / "desktop_agent" / "protocol.py"
    spec = importlib.util.spec_from_file_location("deskbuddy_agent_protocol", path)
    protocol = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(protocol)
    envelope = {"action":"open_app", "application":"chrome", "request_id":"test", "expires_at":time.time()+30}
    assert protocol.validate_remote_command(envelope) == {"action":"open_app", "application":"chrome"}
    for changed in ({"application":"cmd"}, {"action":"run_shell"}, {"expires_at":time.time()-1}, {"extra":True}):
        with pytest.raises(ValueError):
            protocol.validate_remote_command({**envelope, **changed})
    monkeypatch.setenv("DESKBUDDY_WS_URL", "ws://remote.example/ws/agent/")
    with pytest.raises(ValueError):
        protocol.server_uri("DEV_TEST")
    monkeypatch.setenv("DESKBUDDY_WS_URL", "wss://remote.example/ws/agent/")
    assert protocol.server_uri("DEV_TEST") == "wss://remote.example/ws/agent/DEV_TEST"
