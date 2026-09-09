#!/bin/bash

# ============================================
# DeskBuddy - Simple CLI Script
# ============================================
# A simple script to setup, start, stop,
# and manage the DeskBuddy backend server.
# ============================================

# Find the project root (one folder up from scripts/)
PROJECT_DIR="$(cd "$(dirname "$0")/.." && pwd)"
BACKEND_DIR="$PROJECT_DIR/backend"
AGENT_DIR="$PROJECT_DIR/desktop_agent"
VENV_DIR="$PROJECT_DIR/venv"
PID_FILE="$PROJECT_DIR/.backend.pid"
LOG_FILE="$BACKEND_DIR/logs/api.log"

# ============================================
# setup - Install everything needed
# ============================================
setup() {
    echo ""
    echo "========================================="
    echo "  Setting up DeskBuddy..."
    echo "========================================="
    echo ""

    # Check if Python is installed
    if command -v python3 &> /dev/null; then
        PYTHON=python3
    elif command -v python &> /dev/null; then
        PYTHON=python
    else
        echo "ERROR: Python is not installed."
        echo "Please install Python 3.10 or higher."
        exit 1
    fi

    echo "Using Python: $($PYTHON --version)"

    # Create virtual environment if it doesn't exist
    if [ ! -d "$VENV_DIR" ]; then
        echo "Creating virtual environment..."
        $PYTHON -m venv "$VENV_DIR"
        echo "Virtual environment created."
    else
        echo "Virtual environment already exists."
    fi

    # Activate virtual environment
    source "$VENV_DIR/bin/activate"

    # Install backend dependencies
    if [ -f "$BACKEND_DIR/requirements.txt" ]; then
        echo "Installing backend dependencies..."
        pip install -r "$BACKEND_DIR/requirements.txt" --quiet
        echo "Backend dependencies installed."
    else
        echo "WARNING: backend/requirements.txt not found!"
    fi

    # Install desktop agent dependencies
    if [ -f "$AGENT_DIR/requirements.txt" ]; then
        echo "Installing desktop agent dependencies..."
        pip install -r "$AGENT_DIR/requirements.txt" --quiet
        echo "Desktop agent dependencies installed."
    else
        echo "WARNING: desktop_agent/requirements.txt not found!"
    fi

    # Create .env from example if it doesn't exist
    if [ ! -f "$BACKEND_DIR/.env" ] && [ -f "$BACKEND_DIR/.env.example" ]; then
        cp "$BACKEND_DIR/.env.example" "$BACKEND_DIR/.env"
        echo "Created .env file from .env.example"
        echo "IMPORTANT: Edit backend/.env and add your API keys!"
    fi

    # Make sure logs directory exists
    mkdir -p "$BACKEND_DIR/logs"

    echo ""
    echo "Setup complete!"
    echo "You can now start the server with: ./scripts/ai-assistant.sh start"
    echo ""
}

# ============================================
# start - Start the backend server
# ============================================
start() {
    echo ""

    # Check if already running
    if [ -f "$PID_FILE" ]; then
        OLD_PID=$(cat "$PID_FILE")
        if kill -0 "$OLD_PID" 2> /dev/null; then
            echo "DeskBuddy is already running (PID: $OLD_PID)"
            return
        else
            # PID file exists but process is dead, clean up
            rm "$PID_FILE"
        fi
    fi

    # Check if venv exists
    if [ ! -d "$VENV_DIR" ]; then
        echo "ERROR: Virtual environment not found."
        echo "Run './scripts/ai-assistant.sh setup' first."
        exit 1
    fi

    # Activate venv
    source "$VENV_DIR/bin/activate"

    # Start the backend server in the background
    cd "$BACKEND_DIR"
    nohup python -m uvicorn main:app --host 0.0.0.0 --port 8000 >> "$LOG_FILE" 2>&1 &
    echo $! > "$PID_FILE"
    cd "$PROJECT_DIR"

    echo "DeskBuddy started (PID: $(cat "$PID_FILE"))"
    echo "Server running at: http://localhost:8000"
    echo "API Docs: http://localhost:8000/docs"
    echo ""
}

# ============================================
# stop - Stop the backend server
# ============================================
stop() {
    echo ""

    if [ ! -f "$PID_FILE" ]; then
        echo "DeskBuddy is not running."
        return
    fi

    PID=$(cat "$PID_FILE")

    if kill -0 "$PID" 2> /dev/null; then
        kill "$PID"
        rm "$PID_FILE"
        echo "DeskBuddy stopped (PID: $PID)"
    else
        rm "$PID_FILE"
        echo "DeskBuddy was not running (cleaned up stale PID file)."
    fi

    echo ""
}

# ============================================
# restart - Stop then start
# ============================================
restart() {
    stop
    start
}

# ============================================
# status - Check if the server is running
# ============================================
status() {
    echo ""

    if [ -f "$PID_FILE" ]; then
        PID=$(cat "$PID_FILE")
        if kill -0 "$PID" 2> /dev/null; then
            echo "DeskBuddy is running (PID: $PID)"
        else
            echo "DeskBuddy is not running (stale PID file found)."
            rm "$PID_FILE"
        fi
    else
        echo "DeskBuddy is not running."
    fi

    echo ""
}

# ============================================
# logs - Show the application logs
# ============================================
logs() {
    if [ ! -f "$LOG_FILE" ]; then
        echo "No log file found at: $LOG_FILE"
        echo "Start the server first."
        exit 1
    fi

    echo "Showing logs (press Ctrl+C to stop)..."
    echo ""
    tail -f "$LOG_FILE"
}

# ============================================
# help - Show available commands
# ============================================
show_help() {
    echo ""
    echo "DeskBuddy - CLI Tool"
    echo ""
    echo "Usage: ./scripts/ai-assistant.sh <command>"
    echo ""
    echo "Commands:"
    echo "  setup     - Set up the project (venv + dependencies)"
    echo "  start     - Start the backend server"
    echo "  stop      - Stop the backend server"
    echo "  restart   - Restart the backend server"
    echo "  status    - Check if the server is running"
    echo "  logs      - Follow the server logs"
    echo "  help      - Show this help message"
    echo ""
    echo "Examples:"
    echo "  ./scripts/ai-assistant.sh setup"
    echo "  ./scripts/ai-assistant.sh start"
    echo "  ./scripts/ai-assistant.sh status"
    echo "  ./scripts/ai-assistant.sh logs"
    echo "  ./scripts/ai-assistant.sh stop"
    echo ""
}

# ============================================
# Main - Route the command
# ============================================
case "$1" in
    setup)
        setup
        ;;
    start)
        start
        ;;
    stop)
        stop
        ;;
    restart)
        restart
        ;;
    status)
        status
        ;;
    logs)
        logs
        ;;
    help)
        show_help
        ;;
    *)
        echo "Usage: $0 {setup|start|stop|restart|status|logs|help}"
        exit 1
        ;;
esac
