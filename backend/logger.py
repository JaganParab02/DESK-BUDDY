"""Metadata-only JSON events. No request payloads or exception traces."""
import json
import logging
from contextvars import ContextVar
from datetime import datetime, timezone

from config import settings

request_id = ContextVar("request_id", default=None)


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


def event(name, *, level=logging.INFO, **fields):
    correlation = request_id.get()
    if correlation:
        fields["request_id"] = correlation
    logger.log(level, name, extra={"fields": fields})
