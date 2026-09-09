"""
command_handler.py — Command Handler / Router

Receives a parsed JSON command (as a Python dict) and routes it
to the appropriate module based on the 'action' field.

Supported actions:
    • open_app         → app_control.open_application()
    • get_system_status → system_monitor.get_system_status()
    • take_screenshot   → screenshot.take_screenshot()
    • search_file       → file_search.search_files()
"""

import logging

from app_control import open_application
from system_monitor import get_system_status
from screenshot import take_screenshot
from file_search import search_files

# Configure module-level logger
logger = logging.getLogger(__name__)

# ──────────────────────────────────────────────
# Supported action names (for validation)
# ──────────────────────────────────────────────
SUPPORTED_ACTIONS = ["open_app", "get_system_status", "take_screenshot", "search_file"]


def handle_command(command: dict) -> dict:
    """
    Route an incoming command to the correct module.

    Parameters
    ----------
    command : dict
        A parsed JSON command. Must contain an 'action' key.
        Some actions require additional keys:
            - open_app     → requires 'application'
            - search_file  → requires 'query'

    Returns
    -------
    dict
        The response from the target module, always containing
        at least a 'status' and 'message' field.
    """
    # ── Validate the command structure ──
    if not isinstance(command, dict):
        error_msg = "Invalid command format. Expected a JSON object (dict)."
        logger.error(error_msg)
        return {"status": "error", "message": error_msg}

    action = command.get("action")

    if not action:
        error_msg = (
            "Missing 'action' field in command. "
            f"Supported actions: {', '.join(SUPPORTED_ACTIONS)}"
        )
        logger.error(error_msg)
        return {"status": "error", "message": error_msg}

    logger.info(f"Received action: '{action}'")

    # ── Route to the appropriate module ──

    if action == "open_app":
        # Requires the 'application' field
        application = command.get("application")
        if not application:
            error_msg = "Missing 'application' field for 'open_app' action."
            logger.error(error_msg)
            return {"status": "error", "message": error_msg}
        return open_application(application)

    elif action == "get_system_status":
        return get_system_status()

    elif action == "take_screenshot":
        return take_screenshot()

    elif action == "search_file":
        # Requires the 'query' field
        query = command.get("query")
        if not query:
            error_msg = "Missing 'query' field for 'search_file' action."
            logger.error(error_msg)
            return {"status": "error", "message": error_msg}
        return search_files(query)

    else:
        error_msg = (
            f"Unknown action: '{action}'. "
            f"Supported actions: {', '.join(SUPPORTED_ACTIONS)}"
        )
        logger.warning(error_msg)
        return {"status": "error", "message": error_msg}
