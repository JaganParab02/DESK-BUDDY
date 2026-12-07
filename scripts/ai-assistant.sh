#!/usr/bin/env bash
# DeskBuddy local development helper (POSIX / WSL).
set -euo pipefail
PROJECT_DIR="$(cd "$(dirname "$0")/.." && pwd)"
BACKEND_DIR="$PROJECT_DIR/backend"
VENV_DIR="$PROJECT_DIR/venv"
PID_FILE="$PROJECT_DIR/.backend.pid"
LOG_FILE="$BACKEND_DIR/logs/api.log"
PY="$VENV_DIR/bin/python"

setup() {
    local python_bin
    python_bin="$(command -v python3 || command -v python)"
    "$python_bin" -c 'import sys; assert sys.version_info >= (3, 10), "Python 3.10 or newer required"'
    [[ -x "$PY" ]] || "$python_bin" -m venv "$VENV_DIR"
    "$PY" -m pip install -r "$BACKEND_DIR/requirements.txt"
    "$PY" -m pip install -r "$PROJECT_DIR/desktop_agent/requirements.txt"
    [[ -f "$BACKEND_DIR/.env" ]] || cp "$BACKEND_DIR/.env.example" "$BACKEND_DIR/.env"
    # Add a unique JWT key for a fresh install; preserve an existing configured key.
    "$PY" - "$BACKEND_DIR/.env" <<'PY'
from pathlib import Path
import secrets, sys, os
from dotenv import dotenv_values
p = Path(sys.argv[1])
if not dotenv_values(p).get('JWT_SECRET_KEY'):
    with p.open('a') as f:
        f.write('\nJWT_SECRET_KEY=' + secrets.token_urlsafe(48) + '\n')
try:
    os.chmod(p, 0o600)
except OSError:
    pass
PY
    mkdir -p "$BACKEND_DIR/logs"
    echo "Setup complete. Configure backend/.env if you want a different AI provider."
}

running() {
    [[ -f "$PID_FILE" ]] && kill -0 "$(cat "$PID_FILE")" 2>/dev/null
}

start() {
    if running; then echo "DeskBuddy already running"; return; fi
    [[ -x "$PY" ]] || { echo "Run setup first"; return 1; }
    mkdir -p "$BACKEND_DIR/logs"
    cd "$BACKEND_DIR"
    nohup "$PY" -m uvicorn main:app --host 127.0.0.1 --port 8000 --ws-max-size 262144 --ws-max-queue 16 >> "$LOG_FILE" 2>&1 &
    echo $! > "$PID_FILE"
    # Verify startup rather than claiming that a launched PID means the app is ready.
    for _ in {1..20}; do
        if "$PY" -c 'from urllib.request import urlopen; urlopen("http://127.0.0.1:8000/health", timeout=0.5).close()' 2>/dev/null && running; then
            echo "DeskBuddy running: http://127.0.0.1:8000/docs"
            return
        fi
        if ! running; then break; fi
        sleep 0.25
    done
    echo "Server did not report ready. Check $LOG_FILE" >&2
    return 1
}

stop() {
    if running; then
        kill "$(cat "$PID_FILE")"
        echo "Stop signal sent"
    else
        echo "DeskBuddy is not running"
    fi
    rm -f "$PID_FILE"
}

case "${1:-help}" in
    setup) setup ;;
    start) start ;;
    stop) stop ;;
    restart) stop; start ;;
    status) if running; then echo "Running (PID $(cat "$PID_FILE"))"; else echo "Not running"; fi ;;
    logs) tail -f "$LOG_FILE" ;;
    help) echo "Usage: $0 {setup|start|stop|restart|status|logs|help}" ;;
    *) echo "Unknown command" >&2; exit 2 ;;
esac
