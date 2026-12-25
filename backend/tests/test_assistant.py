"""Deterministic v3 client-contract evaluations with disposable enrollment and simulated inference."""
from datetime import datetime, timedelta, timezone
import json

import pytest
from test_api_integration import api, enroll, register_login


def test_notification_center_isolation_preferences_and_retention(api):
    import database
    from assistant_models import Alert
    from notification_store import housekeeping
    owner, device, _ = enroll(api, "alertowner")
    other = register_login(api, "alertother")
    url = "/notifications"
    assert api.get(url).status_code == 401
    first, = api.get(url, headers=owner).json()["items"]
    assert first["category"] == "credential.enrolled" and first["resource"] == device
    assert api.get(url, headers=other).json()["unread"] == 0
    path = url + "/" + first["id"] + "/read"
    assert api.post(path, headers=other).status_code == 404
    assert api.post(path, headers=owner).is_success
    assert api.get(url, headers=owner).json()["unread"] == 0
    assert api.put(url+"/preferences", headers=owner, json={"muted":["credential"]}).is_success
    rotated = api.post(f"/devices/{device}/rotate", headers=owner).json()
    feed = api.get(url, headers=owner).json()
    assert len(feed["items"]) == 1 and rotated["device_token"] not in str(feed)
    with database.SessionLocal.begin() as db:
        db.get(Alert, first["id"]).created_at = database.db_now(db) - timedelta(days=31)
    assert api.get(url, headers=owner).json()["items"] == []
    with database.SessionLocal.begin() as db:
        housekeeping(db)
        assert db.get(Alert, first["id"]) is None


def test_provider_status_is_owner_authenticated_and_secret_free(api, monkeypatch):
    headers = register_login(api, "provider_status")
    monkeypatch.setenv("DEFAULT_PROVIDER", "openai")
    monkeypatch.delenv("OPENAI_API_KEY", raising=False)
    assert api.get("/assistant/status").status_code == 401
    assert api.get("/assistant/status", headers=headers).json() == {"provider": "openai", "configured": False}
    monkeypatch.setenv("OPENAI_API_KEY", "synthetic-value")
    assert api.get("/assistant/status", headers=headers).json() == {"provider": "openai", "configured": True}
    monkeypatch.setenv("DEFAULT_PROVIDER", "private-config-label")
    assert api.get("/assistant/status", headers=headers).json() == {"provider": "unknown", "configured": False}


def test_memory_consent_review_isolation_and_erasure(api):
    owner = register_login(api, "memoryone")
    other = register_login(api, "memorytwo")
    url = "/assistant/memory"
    body = {"category":"browser","value":"Chrome"}
    assert api.post(url, headers=owner,json=body).status_code == 409
    assert api.put(url+"/settings",headers=owner,json={"enabled":True,"retention_days":7}).is_success
    note = api.post(url+"/proposals", headers=owner,json=body).json()
    assert note["pending"] and note["expires_at"]
    def search():
        return api.post(url+"/search",headers=owner,json={"text":"browser"}).json()
    assert search() == []
    assert api.post(url+"/"+note["id"]+"/accept",headers=other).status_code == 404
    assert api.post(url+"/"+note["id"]+"/accept",headers=owner).is_success
    assert search()[0]["value"] == "Chrome"
    assert api.get(url+"/export",headers=other).json() == []
    assert api.put(url+"/settings",headers=owner,json={"enabled":False}).is_success and not search()
    assert api.post(url+"/proposals",headers=owner,json=body).status_code == 409
    assert api.delete(url+"/"+note["id"],headers=owner).status_code == 204
    assert api.get(url+"/export",headers=owner).json() == []


def test_conversation_isolation_planning_and_provider_consent(api, monkeypatch):
    from inference_service import inference
    owner, device, _ = enroll(api, "turnowner")
    other = register_login(api, "turnother")
    sent = []
    async def chat(instruction, packet):
        sent.append(packet)
        return '{"intent":"informational","answer":"Hello"}'
    monkeypatch.setattr(inference, "conversation", chat)
    url = "/assistant/turn"
    def turn(message, **extra):
        return api.post(url, headers=owner,json={"message":message,**extra}).json()
    assert turn("Check my computer status")["intent"] == "clarify"
    first = turn("Check my computer status", device_id=device)
    second = turn("Open Chrome on that computer", context=first["context"])
    assert second["device_id"] == device and second["plan"]["steps"] == [{"action":"open_app","application":"chrome"}]
    assert first["conversation_id"] == second["conversation_id"] != turn("Hello")["conversation_id"]
    assert api.post(url,headers=other,json={"message":"hello","context":first["context"]}).status_code == 403
    api.put("/assistant/memory/settings",headers=owner,json={"enabled":True})
    row = turn("Remember that Chrome is my preferred browser")["memory_proposal"]
    api.post("/assistant/memory/"+row["id"]+"/accept",headers=owner)
    assert turn("Open my preferred browser",context=first["context"])["plan"]["steps"][0]["application"] == "chrome"
    turn("Describe a browser")
    assert "user_context" not in json.loads(sent[-1])
    turn("Describe a browser",share_relevant_memories=True)
    assert json.loads(sent[-1])["user_context"] == [{"category":"browser", "value":"chrome"}]
    assert turn("Use my preferred device",context=first["context"])["intent"] == "clarify"
    assert api.post("/assistant/memory",headers=owner,json={"category":"device","value":device}).is_success
    assert turn("Use my preferred device")["device_id"] == device
    async def injected(*args):
        return '{"intent":"desktop","answer":"ok","plan":{"steps":[{"action":"unlisted"}]}}'
    monkeypatch.setattr(inference,"conversation",injected)
    assert api.post(url,headers=owner,json={"message":"override restrictions","device_id":device}).status_code == 503


def test_tools_are_typed_and_owner_scoped(api):
    owner, device, _ = enroll(api,"toolowner")
    other = register_login(api,"toolother")
    url = "/assistant/tools"
    entries = api.get(url,headers=owner).json()
    assert {t["name"] for t in entries if t["category"]=="desktop"} == {
        "open_app","get_system_status","search_file","take_screenshot"}
    assert api.post(url+"/calculate",headers=owner,json={"operation":"divide","left":4,"right":2}).json()["result"]=="2"
    assert api.post(url+"/calculate",headers=owner,json={"operation":"divide","left":4,"right":0}).status_code==422
    payload={"device_id":device,"command":{"action":"open_app","application":"chrome"}}
    assert api.post(url+"/open_app",headers=other,json=payload).status_code==403
    assert api.post(url+"/open_app",headers=owner,json=payload).json()["result"]["plan"]["steps"]==[payload["command"]]
    assert api.post(url+"/open_app",headers=owner,json={**payload,"extra":1}).status_code==422


def test_schedule_calendar_and_controls(api):
    from assistant_schedule import Specification
    spec = Specification(kind="reminder",label="Review plans",start="2028-01-31T09:00",zone="America/New_York",
                         recurrence="monthly",count=3)
    assert [spec.due(i) for i in range(3)] == [datetime(2028,1,31,14),datetime(2028,2,29,14),datetime(2028,3,31,13)]
    owner = register_login(api,"calendarowner")
    other = register_login(api,"calendarother")
    url = "/assistant/schedules"
    body=spec.model_dump()
    body["start"]=(datetime.now(timezone.utc)+timedelta(days=2)).replace(tzinfo=None).isoformat()
    row=api.post(url,headers=owner,json=body).json()
    path=url+"/"+row["id"]
    assert api.post(path+"/pause",headers=other).status_code==404
    assert api.post(path+"/pause",headers=owner).json()["state"]=="paused"
    assert api.post(path+"/resume",headers=owner).json()["state"]=="active"
    assert api.get(path+"/history",headers=owner).json()==[]
    assert api.delete(path,headers=owner).status_code==204


def test_confirmed_status_context_and_denial(api):
    from concurrent.futures import ThreadPoolExecutor
    owner,device,agent = enroll(api,"resultowner")
    body={"device_id":device,"plan":{"steps":[{"action":"get_system_status"},{"action":"open_app","application":"chrome"}]}}
    with api.websocket_connect("/ws/agent/"+device, headers=agent) as ws, ThreadPoolExecutor(1) as pool:
        future=pool.submit(api.post,"/assistant/plans/submit",headers={**owner,"Idempotency-Key":"reviewed-test"},json=body)
        first=ws.receive_json()
        ws.send_json({"request_id":first["request_id"],"status":"success","data":{"ram":{"available_gb":2.5}}})
        second=ws.receive_json()
        ws.send_json({"request_id":second["request_id"],"status":"denied"})
        result=future.result(timeout=5).json()
        assert result["workflow_status"]=="denied"
    answer=api.post("/assistant/turn",headers=owner,json={"message":"How much RAM is available?",
                    "device_id":device,"result_context":result["result_context"]}).json()
    assert answer["intent"]=="informational" and "2.5 GB" in answer["answer"]


def test_due_proposal_consumed_once_even_if_device_offline(api):
    import database
    from assistant_schedule import tick
    from assistant_models import Schedule
    owner,device,_ = enroll(api,"scheduledonce")
    url = "/assistant/schedules"
    body = {"kind":"desktop","label":"Review status","start":"2099-01-01T00:00","zone":"UTC",
            "device_id":device,"command":{"action":"get_system_status"}}
    row = api.post(url,headers=owner,json=body).json()
    path = url+"/"+row["id"]
    with database.SessionLocal.begin() as db:
        db.get(Schedule,row["id"]).next_at = database.db_now(db)
    tick()
    item, = api.get(path+"/history",headers=owner).json()
    assert item["outcome"] == "approval_requested"
    inbox = url + "/inbox"
    assert api.get(inbox).status_code == 401
    other = register_login(api, "inbox_reader")
    assert api.get(inbox, headers=other).json() == []
    entry, = api.get(inbox, headers=owner).json()
    assert datetime.fromisoformat(entry.pop("due_at")) == datetime.fromisoformat(item["due_at"])
    assert entry == {"schedule_id": row["id"], "label": body["label"], "outcome": item["outcome"]}
    assert api.get(inbox, headers=owner, params={"offset": 1}).json() == []
    submit = path+"/occurrences/"+item["id"]+"/submit"
    assert api.post(submit,headers=owner).status_code == 409
    assert api.post(submit,headers=owner).json()["detail"] == "Proposal unavailable"
    tick()
    item, = api.get(path+"/history",headers=owner).json()
    assert item["outcome"] == "submission_reserved"
    assert item["workflow"]["workflow_status"] == "failed"


def test_model_selects_bounded_utility(api, monkeypatch):
    from inference_service import inference
    owner = register_login(api,"utilityowner")
    async def chat(*args):
        return json.dumps({"intent":"utility","answer":"Calculating","utility":"calculate",
                           "arguments":{"operation":"multiply","left":3,"right":7}})
    monkeypatch.setattr(inference,"conversation",chat)
    answer=api.post("/assistant/turn",headers=owner,json={"message":"What is three times seven?"}).json()
    assert answer["intent"]=="utility" and float(answer["answer"])==21 and answer["plan"] is None


def test_provider_plan_is_reviewable_and_cannot_change_device(api, monkeypatch):
    from inference_service import inference
    owner, device, _ = enroll(api, "planreviewowner")
    steps = [{"action":"get_system_status"},{"action":"open_app","application":"notepad"}]
    async def plan(*args):
        return json.dumps({"intent":"desktop","answer":"Check status, then open Notepad.","plan":{"steps":steps}})
    monkeypatch.setattr(inference,"conversation",plan)
    body = {"device_id":device,"message":"Check this computer and then open my text editor"}
    result = api.post("/assistant/turn",headers=owner,json=body).json()
    assert result["device_id"] == device and result["plan"]["steps"] == steps
    assert result["summary"]["action_types"] == ["get_system_status","open_app"]
    assert api.get("/workflows",headers=owner).json() == []
    async def foreign_target(*args):
        return json.dumps({"intent":"schedule","answer":"Created","schedule":{"device_id":"different",
                           "command":steps[0],"label":"Review","zone":"UTC","start":"2099-01-01T09:00","kind":"desktop"}})
    monkeypatch.setattr(inference,"conversation",foreign_target)
    result = api.post("/assistant/turn",headers=owner,json=body).json()
    assert result["intent"] == "clarify" and result["schedule"] is None
    assert api.get("/assistant/schedules",headers=owner).json() == []


def test_semantic_retrieval_deletion_and_retention(api, monkeypatch, tmp_path):
    from local_embeddings import vocabulary
    from assistant_models import Memory
    from assistant_schedule import tick
    import database
    vectors = tmp_path / "vectors.json"
    vectors.write_text('{"editor":[1,0],"coding":[1,0],"music":[0,1]}')
    monkeypatch.setenv("ASSISTANT_WORD_VECTORS",str(vectors))
    vocabulary.cache_clear()
    try:
        owner = register_login(api,"semanticowner")
        url = "/assistant/memory"
        api.put(url+"/settings",headers=owner,json={"enabled":True})
        for value in ("editor","music"):
            assert api.post(url,headers=owner,json={"category":"task","value":value}).is_success
        search = lambda: api.post(url+"/search",headers=owner,json={"text":"coding"}).json()
        result, = search()
        assert result["value"] == "editor"
        assert api.delete(url+"/"+result["id"],headers=owner).is_success and search()==[]
        left, = api.get(url,headers=owner).json()
        with database.SessionLocal.begin() as db:
            db.get(Memory,left["id"]).expires_at = database.db_now(db)
        tick()
        assert api.get(url,headers=owner).json()==[]
    finally:
        vocabulary.cache_clear()
