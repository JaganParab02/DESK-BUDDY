"""Synthetic status responder for the Playwright loopback fixture."""
import json
import sys
from websockets.sync.client import connect

device_id, credential = json.loads(sys.stdin.readline())
with connect("ws://127.0.0.1:18741/ws/agent/" + device_id,
             additional_headers={"Authorization": "Bearer " + credential}) as socket:
    print("connected", flush=True)
    for message in socket:
        request = json.loads(message)
        result = {"request_id": request["request_id"], "status": "denied"}
        if request["action"] == "get_system_status":
            result.update(status="success", data={"ram": {"available_gb": 2.5}})
        socket.send(json.dumps(result))
