"""Decode untrusted agent messages without accepting invalid JSON values."""
import json
import math


def finite_number(value):
    number = float(value)
    if not math.isfinite(number):
        raise ValueError("Invalid JSON number")
    return number


def decode(text):
    data = json.loads(text, parse_float=finite_number, parse_constant=finite_number)
    if not isinstance(data, dict):
        raise ValueError("Expected a JSON object")
    json.dumps(data, ensure_ascii=False, allow_nan=False).encode()
    return data


def response(data):
    status = data.get("status")
    if not isinstance(status, str) or status not in {"success", "error", "timeout", "denied"}:
        return {"status": "unknown", "message": "Invalid device response"}
    return {key: value for key, value in data.items() if key != "request_id"}
