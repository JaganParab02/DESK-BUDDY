"""
agent_client.py — Desktop Agent Communication Client

Currently mocks the communication with the local Desktop Agent.
Will be updated to use WebSockets or direct networking in the future.
"""

from logger import api_logger

def send_command(command: dict) -> dict:
    """
    Simulates sending a command to the Desktop Agent.
    
    Args:
        command (dict): The command payload to send.
        
    Returns:
        dict: A mock response from the Desktop Agent.
    """
    api_logger.info(f"Sending command to Desktop Agent: {command}")
    print(f"Sending command to Desktop Agent: {command}")
    
    # Mock response
    return {
        "status": "success",
        "message": "Command executed successfully"
    }
