"""
websocket_manager.py — Manages Desktop Agent WebSocket Connections

Handles active WebSocket connections, sending commands, and matching 
asynchronous responses to their original REST API requests using Futures.
"""

import asyncio
import uuid
import json
from fastapi import WebSocket
from logger import api_logger

class ConnectionManager:
    def __init__(self):
        # Maps device_id to active WebSocket
        self.active_connections: dict[str, WebSocket] = {}
        # Maps request_id to asyncio.Future
        self.pending_requests: dict[str, asyncio.Future] = {}

    async def connect(self, websocket: WebSocket, device_id: str):
        """Accepts a connection and stores it."""
        await websocket.accept()
        self.active_connections[device_id] = websocket
        api_logger.info(f"Agent {device_id} connected")
        print(f"Agent {device_id} connected")

    def disconnect(self, device_id: str):
        """Removes a connection on disconnect."""
        if device_id in self.active_connections:
            del self.active_connections[device_id]
            api_logger.info(f"Agent {device_id} disconnected")
            print(f"Agent {device_id} disconnected")

    async def send_command_and_wait(self, device_id: str, command: dict, timeout: int = 30) -> dict:
        """
        Sends a command to a specific device and waits for its response.
        Uses a Future and request_id to correlate the asynchronous response.
        """
        if device_id not in self.active_connections:
            error_msg = f"Device {device_id} is offline"
            api_logger.warning(error_msg)
            return {"status": "error", "message": error_msg}

        websocket = self.active_connections[device_id]
        
        # Generate a unique request ID
        request_id = str(uuid.uuid4())
        command["request_id"] = request_id
        
        # Create a Future to wait for the response
        loop = asyncio.get_running_loop()
        future = loop.create_future()
        self.pending_requests[request_id] = future

        try:
            api_logger.info(f"Sending command to {device_id} (req: {request_id}): {command}")
            await websocket.send_json(command)
            
            # Wait for the future to be resolved by receive_response
            response = await asyncio.wait_for(future, timeout=timeout)
            return response
            
        except asyncio.TimeoutError:
            api_logger.error(f"Command timeout for {device_id} (req: {request_id})")
            return {"status": "error", "message": f"Command timed out after {timeout} seconds"}
        except Exception as e:
            api_logger.error(f"Error sending command to {device_id}: {e}")
            return {"status": "error", "message": f"Communication error: {e}"}
        finally:
            # Cleanup the pending request
            if request_id in self.pending_requests:
                del self.pending_requests[request_id]

    def receive_response(self, response: dict):
        """
        Resolves the pending request Future when a response arrives from the agent.
        """
        request_id = response.get("request_id")
        if not request_id:
            api_logger.warning(f"Received response without request_id: {response}")
            return
            
        if request_id in self.pending_requests:
            future = self.pending_requests[request_id]
            if not future.done():
                future.set_result(response)
                api_logger.info(f"Resolved request {request_id}")
        else:
            api_logger.warning(f"Received response for unknown request {request_id}: {response}")

# Create a global instance of the connection manager
manager = ConnectionManager()
