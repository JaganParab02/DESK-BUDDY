"""Local JSON testing and visible, consent-based remote agent mode."""
import argparse
import getpass
import json
import logging
import sys
from command_handler import handle_command
from websocket_client import start_websocket_client

logging.basicConfig(level=logging.WARNING, format="%(asctime)s | %(levelname)s | %(message)s")

def process_input(raw_input: str) -> dict:
    try:
        return handle_command(json.loads(raw_input))
    except (ValueError, TypeError):
        return {"status": "error", "message": "Invalid JSON command"}
    except Exception:
        return {"status": "error", "message": "Local command failed"}

def run_interactive():
    print("DeskBuddy local JSON mode. Enter 'quit' to exit.")
    try:
        while True:
            raw = input("Command: ").strip()
            if raw.lower() in {"exit", "quit", "q"}:
                break
            print(json.dumps(process_input(raw), indent=2))
    except (EOFError, KeyboardInterrupt):
        print("\nExiting.")

def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--server", metavar="DEVICE_ID", help="Connect and approve remote requests locally")
    parser.add_argument("command", nargs="?", help="Local JSON command")
    args = parser.parse_args()
    if args.server:
        if args.command:
            parser.error("Do not pass device tokens on the command line; enter the token when prompted.")
        if not sys.stdin.isatty():
            parser.error("A local interactive terminal is required for approval.")
        token = getpass.getpass("Device token: ")
        if not token:
            parser.error("Device token is required")
        start_websocket_client(args.server, token)
    elif args.command:
        print(json.dumps(process_input(args.command), indent=2))
    else:
        run_interactive()

if __name__ == "__main__":
    main()
