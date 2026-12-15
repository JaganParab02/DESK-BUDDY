"""Typed, authenticated tools. Desktop handlers return explicit review requests."""
import asyncio
from dataclasses import dataclass
from datetime import datetime, timezone
from decimal import Decimal
from typing import Literal
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from fastapi import APIRouter, HTTPException
from pydantic import Field, JsonValue, ValidationError, create_model
from sqlalchemy import select
from starlette.concurrency import run_in_threadpool

from assistant_memory import Note, NoteQuery, Owner, owner_transaction, propose, ranked
import assistant_schedule as schedules
from assistant_service import context
from models import Device, Workflow
from schemas import DeviceId, OpenApp, ReviewedPlan, Screenshot, SearchFile, StrictModel, SystemStatus

router = APIRouter(prefix="/assistant/tools", tags=["Typed tools"])


class Empty(StrictModel):
    pass


class Identity(StrictModel):
    id: str = Field(min_length=1, max_length=64)


class Continuation(StrictModel):
    context: str = Field(max_length=4000)


class Numbers(StrictModel):
    operation: Literal["add", "subtract", "multiply", "divide"]
    left: float = Field(ge=-1e12, le=1e12)
    right: float = Field(ge=-1e12, le=1e12)


class Clock(StrictModel):
    zone: str = Field(default="UTC", max_length=80)
    instant: str | None = Field(default=None, max_length=48)


class Text(StrictModel):
    operation: Literal["upper", "lower", "word_count"]
    text: str = Field(max_length=2000)


class Revision(Identity):
    specification: schedules.Specification


@dataclass(frozen=True)
class Tool:
    description: str
    category: str
    inputs: type
    output: type
    handler: object
    effect: str


registry = {}


def register(name, description, category, inputs, result_type, handler, effect="read"):
    if name in registry:
        raise RuntimeError("Duplicate tool")
    output = create_model(name + "_result", __base__=StrictModel, result=(result_type, ...))
    registry[name] = Tool(description, category, inputs, output, handler, effect)


def desktop(body, user):
    with owner_transaction(user) as db:
        if not schedules.device_ok(db, user.id, body.device_id):
            raise HTTPException(403, "Device unavailable")
    return ReviewedPlan(device_id=body.device_id, plan={"steps":[body.command]})


for name, schema, description in [
    ("open_app", OpenApp, "Propose opening an approved application"),
    ("get_system_status", SystemStatus, "Propose reading system status"),
    ("search_file", SearchFile, "Propose searching approved directories"),
    ("take_screenshot", Screenshot, "Propose capturing a local screenshot"),
]:
    inputs = create_model(name + "_request", __base__=StrictModel, device_id=(DeviceId, ...), command=(schema, ...))
    register(name, description, "desktop", inputs, ReviewedPlan, desktop, "proposal")


def calculate(body, user):
    a, b = Decimal(str(body.left)), Decimal(str(body.right))
    if body.operation == "divide" and not b:
        raise HTTPException(422, "Cannot divide by zero")
    operations = {"add":a.__add__, "subtract":a.__sub__, "multiply":a.__mul__, "divide":a.__truediv__}
    return str(operations[body.operation](b))


def clock(body, user):
    try:
        stamp = datetime.fromisoformat(body.instant) if body.instant else datetime.now(timezone.utc)
        if stamp.tzinfo is None:
            raise ValueError
        return stamp.astimezone(ZoneInfo(body.zone)).isoformat()
    except (OverflowError, ValueError, ZoneInfoNotFoundError):
        raise HTTPException(422, "Provide a timezone and an instant with an offset") from None


def retrieve(body, user):
    with owner_transaction(user) as db:
        return [{"category":m["category"], "value":m["value"]} for m in ranked(db, user.id, body.text)]


def devices(body, user):
    with owner_transaction(user) as db:
        return list(db.scalars(select(Device.device_id).where(Device.user_id == user.id,
                               Device.revoked_at.is_(None)).order_by(Device.id).limit(100)))


def status(body, user):
    with owner_transaction(user) as db:
        value = db.scalar(select(Workflow.status).where(Workflow.id == body.id, Workflow.user_id == user.id))
        if value is None:
            raise HTTPException(404, "Workflow unavailable")
        return value


register("calculate", "Calculate with two bounded numbers", "utility", Numbers, str, calculate)
register("date_time", "Read the current time or convert an offset timestamp", "utility", Clock, str, clock)
register("process_text", "Change case or count words", "utility", Text, str | int,
         lambda b,u: len(b.text.split()) if b.operation == "word_count" else getattr(b.text, b.operation)())
register("retrieve_memory", "Find approved relevant memories", "assistant", NoteQuery, list[dict[str,str]], retrieve)
register("preferences", "Read matching preference labels", "assistant", NoteQuery, list[dict[str,str]],
         lambda b,u: [m for m in retrieve(b,u) if m["category"] in {"application","browser","device","length","language","timezone"}])
register("propose_memory", "Save a pending memory for review", "assistant", Note, str, lambda b,u: propose(b,u)["id"], "write")
register("conversation_context", "Read your signed conversation summary", "assistant", Continuation, dict[str,JsonValue],
         lambda b,u: context(u,b.context))
register("devices", "List your active enrollments", "assistant", Empty, list[str], devices)
register("workflow_status", "Read your workflow state", "assistant", Identity, str, status)
register("propose_schedule", "Preview a calendar schedule", "scheduling", schedules.Specification,
         schedules.Specification, lambda b,u: b, "proposal")
register("list_schedules", "List your schedules", "scheduling", Empty, list[str],
         lambda b,u: [s["id"] for s in schedules.schedules(u)])
register("update_schedule", "Replace your schedule", "scheduling", Revision, str,
         lambda b,u: schedules.modify(b.id,b.specification,u)["state"], "write")
for operation in ("pause","resume"):
    register(operation+"_schedule", operation.title()+" your schedule", "scheduling", Identity, str,
             lambda b,u,op=operation: schedules.transition(b.id,op,u)["state"], "write")
register("cancel_schedule", "Delete your schedule", "scheduling", Identity, type(None),
         lambda b,u: schedules.cancel(b.id,u), "write")


@router.get("")
def catalog(user=Owner):
    return [{"name":name, "description":t.description, "category":t.category, "permission":"authenticated_owner",
             "effect":t.effect, "approval":"local_on_execution" if t.category=="desktop" else "explicit_request",
             "timeout_seconds":5, "errors":[401,403,404,409,422,503],
             "input_schema":t.inputs.model_json_schema(), "output_schema":t.output.model_json_schema()}
            for name,t in registry.items()]


@router.post("/{name}")
async def invoke(name: str, arguments: dict, user=Owner):
    tool = registry.get(name)
    if tool is None:
        raise HTTPException(404, "Unknown tool")
    try:
        body = tool.inputs.model_validate(arguments)
    except ValidationError:
        raise HTTPException(422, "Invalid tool arguments") from None
    try:
        async with asyncio.timeout(5):
            result = await run_in_threadpool(tool.handler, body, user)
    except TimeoutError:
        raise HTTPException(504, "Tool timed out; inspect current state before any retry") from None
    return tool.output(result=result)
