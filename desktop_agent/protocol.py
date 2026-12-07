"""Pure local validation of authorized remote requests and transport configuration."""
import os
import time
from urllib.parse import urlsplit

ALLOWED_APPS = {"chrome", "vscode", "notepad", "explorer"}


def validate_remote_command(envelope: dict) -> dict:
    """Independently enforce the same narrow set of actions on the device."""
    if not isinstance(envelope, dict):
        raise ValueError("Expected object")
    request_id = envelope.get("request_id")
    if not isinstance(request_id, str) or len(request_id) > 64:
        raise ValueError("Invalid request ID")
    expires_at = envelope.get("expires_at")
    if type(expires_at) not in (int, float) or not time.time() < expires_at <= time.time() + 60:
        raise ValueError("Invalid or expired request")
    command = {k: v for k, v in envelope.items() if k not in {"request_id", "expires_at"}}
    action = command.get("action")
    if action == "open_app" and set(command) == {"action", "application"}:
        if isinstance(command["application"], str) and command["application"] in ALLOWED_APPS:
            return command
    elif action == "search_file" and set(command) == {"action", "query"}:
        if isinstance(command["query"], str) and 0 < len(command["query"].strip()) <= 200:
            return command
    elif action in ("get_system_status", "take_screenshot") and set(command) == {"action"}:
        return command
    raise ValueError("Unsupported command or parameters")


def server_uri(device_id: str) -> str:
    base = os.getenv("DESKBUDDY_WS_URL", "ws://localhost:8000/ws/agent/").rstrip("/")
    parsed = urlsplit(base)
    if not parsed.hostname or parsed.username or parsed.password or parsed.query or parsed.fragment:
        raise ValueError("Invalid server URL")
    if parsed.scheme != "wss" and not (parsed.scheme == "ws" and parsed.hostname in {"localhost", "127.0.0.1", "::1"}):
        raise ValueError("Remote servers must use wss://; ws:// is allowed only for loopback")
    if not device_id.startswith("DEV_") or not device_id[4:].isalnum() or len(device_id) > 64:
        raise ValueError("Invalid device ID")
    return f"{base}/{device_id}"
