"""Metadata-only JSON events. No request payloads or exception traces."""
import json
import logging
from contextvars import ContextVar
from datetime import datetime, timezone
from uuid import uuid4

from config import settings

request_id = ContextVar("request_id", default=None)
INSTANCE_ID = uuid4().hex


class EventFormatter(logging.Formatter):
    def format(self, record):
        return json.dumps({
            "time": datetime.now(timezone.utc).isoformat(),
            "level": record.levelname,
            "event": record.msg,
            **getattr(record, "fields", {}),
        })


logger = logging.getLogger("deskbuddy")
logger.setLevel(settings.log_level)
logger.propagate = False
handler = logging.StreamHandler()
handler.setFormatter(EventFormatter())
logger.addHandler(handler)


def quiet_third_party():
    root = logging.getLogger()
    root.setLevel(logging.CRITICAL + 1)
    root.addHandler(logging.NullHandler())
    for namespace in ("httpx", "httpx2", "httpcore", "websockets", "openai", "groq", "google", "urllib3"):
        upstream = logging.getLogger(namespace)
        upstream.handlers = [logging.NullHandler()]
        upstream.propagate = False


def event(name, *, level=logging.INFO, **fields):
    fields.setdefault("instance_id", INSTANCE_ID)
    correlation = request_id.get()
    if correlation:
        fields["request_id"] = correlation
    logger.log(level, name, extra={"fields": fields})
