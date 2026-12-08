"""Visible, locally authorized desktop sessions. No unattended remote execution."""
import asyncio
import json
import logging
import time
from websockets.asyncio.client import connect
from websockets.protocol import State
from command_handler import handle_command
from protocol import validate_remote_command, server_uri

logger = logging.getLogger(__name__)

def local_approval(command: dict) -> bool:
    # JSON encoding escapes control characters so arbitrary input cannot rewrite the terminal prompt.
    print("\nDeskBuddy request:", json.dumps(command, ensure_ascii=True), flush=True)
    try:
        return input("Allow this action on this computer? [y/N]: ").strip().lower() == "y"
    except (EOFError, OSError):
        return False


async def _heartbeat(websocket):
    while True:
        await websocket.send(json.dumps({"type": "heartbeat"}))
        await asyncio.sleep(20)


async def _respond(websocket, envelope):
    request_id = envelope.get("request_id") if isinstance(envelope, dict) else None
    if not isinstance(request_id, str):
        return
    try:
        command = validate_remote_command(envelope)
    except ValueError:
        response = {"status": "denied", "message": "Invalid or expired request"}
    else:
        # Local consent is intentionally required on every remote operation.
        approved = await asyncio.to_thread(local_approval, command)
        if websocket.state is not State.OPEN:
            return
        if not approved:
            response = {"status": "denied", "message": "Local user did not approve the request"}
        elif time.time() >= envelope["expires_at"]:
            response = {"status": "timeout", "message": "Request expired before local approval"}
        else:
            try:
                response = await asyncio.to_thread(handle_command, command)
            except Exception:
                response = {"status": "error", "message": "Local operation failed"}
    response["request_id"] = request_id
    # Keep local logs free of command results. Bound oversized payloads before transmission.
    data = json.dumps(response)
    if len(data.encode("utf-8")) > 250000:
        data = json.dumps({"request_id": request_id, "status": "error", "message": "Result exceeds response size limit"})
    await websocket.send(data)


async def listen_for_commands(device_id: str, device_token: str):
    uri = server_uri(device_id)
    delay = 1
    print("DeskBuddy is running visibly. Remote actions require local approval. Ctrl+C to disconnect.")
    while True:
        try:
            async with connect(uri, additional_headers={"Authorization": f"Bearer {device_token}"},
                               max_size=262144, max_queue=8, open_timeout=10,
                               ping_interval=20, ping_timeout=20) as websocket:
                delay = 1
                print("Connected to DeskBuddy.", flush=True)
                heartbeat = asyncio.create_task(_heartbeat(websocket))
                try:
                    async for message in websocket:
                        try:
                            envelope = json.loads(message)
                        except (ValueError, TypeError):
                            continue
                        await _respond(websocket, envelope)
                finally:
                    heartbeat.cancel()
                    await asyncio.gather(heartbeat, return_exceptions=True)
        except asyncio.CancelledError:
            raise
        except Exception as exc:
            logger.warning("Connection interrupted (%s); reconnecting in %ss", type(exc).__name__, delay)
        await asyncio.sleep(delay)
        delay = min(delay * 2, 30)


def start_websocket_client(device_id: str, device_token: str):
    try:
        asyncio.run(listen_for_commands(device_id, device_token))
    except KeyboardInterrupt:
        print("\nDesktop agent disconnected.")
