"""
main.py — Desktop Agent Entry Point

Accepts JSON commands from the terminal or connects to a remote 
WebSocket server to receive commands.

Usage:
    Interactive mode (Local testing):
        python main.py

    Single-shot mode:
        python main.py '{"action": "get_system_status"}'
        
    Server mode (WebSocket Client):
        python main.py --server [DEVICE_ID] [DEVICE_TOKEN]
"""

import sys
import json
import logging

from command_handler import handle_command
from websocket_client import start_websocket_client

# ──────────────────────────────────────────────
# Logging Configuration
# ──────────────────────────────────────────────
logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s | %(levelname)-8s | %(name)-20s | %(message)s",
    datefmt="%Y-%m-%d %H:%M:%S",
)

logger = logging.getLogger("DesktopAgent")

BANNER = """
╔══════════════════════════════════════════════════╗
║         🖥️  DeskBuddy — Desktop Agent v3.0.0     ║
║                                                  ║
║  Supported Actions:                              ║
║    • open_app          (chrome/vscode/notepad/   ║
║                         explorer)                ║
║    • get_system_status                           ║
║    • take_screenshot                             ║
║    • search_file       (query required)          ║
║                                                  ║
║  Type 'exit' or 'quit' to stop.                  ║
╚══════════════════════════════════════════════════╝
"""

def process_input(raw_input: str) -> dict | None:
    try:
        command = json.loads(raw_input)
    except json.JSONDecodeError as e:
        error_msg = f"Invalid JSON input: {e}"
        logger.error(error_msg)
        return {"status": "error", "message": error_msg}

    return handle_command(command)

def run_interactive() -> None:
    print(BANNER)
    while True:
        try:
            print("\n" + "─" * 50)
            raw = input("📌 Enter JSON command: ").strip()

            if raw.lower() in ("exit", "quit", "q"):
                print("\n👋 Desktop Agent shutting down. Goodbye!")
                break
            if not raw:
                print("⚠️  Empty input. Please enter a valid JSON command.")
                continue

            result = process_input(raw)
            print("\n📤 Response:")
            print(json.dumps(result, indent=4))

        except KeyboardInterrupt:
            print("\n\n👋 Interrupted. Desktop Agent shutting down.")
            break
        except Exception as e:
            logger.error(f"Unexpected error: {e}", exc_info=True)
            print(f"\n❌ Unexpected error: {e}")

def run_single(command_str: str) -> None:
    result = process_input(command_str)
    print(json.dumps(result, indent=4))

if __name__ == "__main__":
    args = sys.argv[1:]
    
    if args and args[0] == "--server":
        # WebSocket Server Mode
        if len(args) < 3:
            print("❌ Error: Missing credentials.")
            print("Usage: python main.py --server [DEVICE_ID] [DEVICE_TOKEN]")
            sys.exit(1)
            
        device_id = args[1]
        device_token = args[2]
        
        logger.info(f"Starting Desktop Agent in SECURE SERVER mode with Device ID: {device_id}")
        start_websocket_client(device_id, device_token)
    elif args:
        # Single-shot mode
        command_string = " ".join(args)
        logger.info(f"Running in single-shot mode")
        run_single(command_string)
    else:
        # Interactive mode
        logger.info("Starting Desktop Agent in interactive mode")
        run_interactive()
