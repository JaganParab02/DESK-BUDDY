"""
websocket_client.py — Desktop Agent WebSocket Client

Connects to the FastAPI backend, listens for incoming commands,
executes them using the command_handler, and sends responses back.
Requires device_id and device_token for authentication.
"""

import asyncio
import json
import logging
import websockets

from command_handler import handle_command

logger = logging.getLogger(__name__)

# Target backend URL
BACKEND_WS_URL = "ws://localhost:8000/ws/agent/"

async def listen_for_commands(device_id: str, device_token: str):
    """
    Main loop: connects to the backend securely and listens for commands indefinitely.
    """
    uri = f"{BACKEND_WS_URL}{device_id}?token={device_token}"
    
    while True:
        try:
            logger.info(f"Connecting to server securely...")
            print(f"Connecting to server securely...")
            
            async with websockets.connect(uri) as websocket:
                logger.info("Connected to server.")
                print("Connected to server.\nWaiting for commands...")
                
                while True:
                    # Wait for a JSON message from the server
                    message = await websocket.recv()
                    command_dict = json.loads(message)
                    
                    logger.info(f"Received command: {command_dict}")
                    
                    request_id = command_dict.get("request_id")
                    
                    try:
                        response = handle_command(command_dict)
                    except Exception as e:
                        logger.error(f"Error executing command: {e}")
                        response = {"status": "error", "message": str(e)}
                        
                    if request_id:
                        response["request_id"] = request_id
                        
                    logger.info(f"Sending response: {response}")
                    await websocket.send(json.dumps(response))
                    
        except websockets.exceptions.ConnectionClosed:
            logger.warning("Connection closed by server. Reconnecting in 5 seconds...")
            print("Connection closed. Reconnecting in 5 seconds...")
            await asyncio.sleep(5)
        except Exception as e:
            logger.error(f"WebSocket error: {e}. Reconnecting in 5 seconds...")
            print(f"Connection error: {e}. Reconnecting in 5 seconds...")
            await asyncio.sleep(5)

def start_websocket_client(device_id: str, device_token: str):
    """
    Entry point to start the asyncio event loop for the WebSocket client.
    """
    try:
        asyncio.run(listen_for_commands(device_id, device_token))
    except KeyboardInterrupt:
        print("\n\n👋 Desktop Agent shutting down. Goodbye!")
