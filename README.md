# 🤖 DeskBuddy — AI Remote Desktop Assistant

A full-stack AI-powered remote desktop control system built with Python. It uses natural language processing to convert plain English commands into structured actions, then executes them on a remote machine via real-time WebSocket communication.

---

## 📋 Table of Contents

- [Overview](#overview)
- [Architecture](#architecture)
- [Project Structure](#project-structure)
- [Features](#features)
- [Tech Stack](#tech-stack)
- [Prerequisites](#prerequisites)
- [Setup & Installation](#setup--installation)
- [CLI Script Reference](#cli-script-reference)
- [Configuration](#configuration)
- [API Reference](#api-reference)
- [Desktop Agent](#desktop-agent)
- [AI Engine](#ai-engine)
- [Database Schema](#database-schema)
- [Logging](#logging)
- [Security](#security)
- [Troubleshooting](#troubleshooting)
- [License](#license)

---

## Overview

The system has two main components:

1. **Backend Server** — A FastAPI REST API + WebSocket server that handles user authentication, device management, AI-powered natural language command parsing, and real-time communication with desktop agents.

2. **Desktop Agent** — A lightweight Python client that runs on the target machine, connects to the backend via WebSocket, receives structured commands, and executes local actions like opening applications, taking screenshots, monitoring system resources, and searching files.

### How It Works

```
User sends natural language command (e.g., "Open Chrome and check my battery")
        ↓
DeskBuddy backend receives the request via REST API (JWT authenticated)
        ↓
AI Engine sends the text to an LLM (Ollama / Groq / OpenAI / Gemini)
        ↓
LLM returns structured JSON: { "steps": [{ "action": "open_app", "application": "chrome" }, ...] }
        ↓
CommandValidator checks the JSON against a security whitelist
        ↓
Backend sends the validated command to the Desktop Agent via WebSocket
        ↓
Desktop Agent executes the action and sends the result back
        ↓
Backend returns the response to the user
```

---

## Architecture

```
┌─────────────────────────────────────────────────────────────────┐
│                        USER / CLIENT                            │
│                   (REST API / Swagger UI)                        │
└────────────────────────┬────────────────────────────────────────┘
                         │  HTTP (JWT Auth)
                         ▼
┌─────────────────────────────────────────────────────────────────┐
│                  DESKBUDDY BACKEND (FastAPI)                    │
│                                                                 │
│  ┌──────────────┐  ┌──────────────┐  ┌──────────────────────┐  │
│  │  Auth Routes  │  │ Device Routes│  │  Command Routes      │  │
│  │  /auth/*      │  │ /devices/*   │  │  POST /command       │  │
│  └──────────────┘  └──────────────┘  │  WS /ws/agent/{id}   │  │
│                                       └──────────┬───────────┘  │
│  ┌──────────────────────────────────┐            │              │
│  │         AI ENGINE                │            │              │
│  │  CommandParser → LLMManager      │            │              │
│  │  Providers: Ollama │ Groq │      │            │              │
│  │             OpenAI │ Gemini      │            │              │
│  └──────────────────────────────────┘            │              │
│  ┌──────────────────────────────────┐            │              │
│  │  SQLite Database (SQLAlchemy)    │            │              │
│  │  Users │ Devices │ CommandLogs   │            │              │
│  └──────────────────────────────────┘            │              │
└──────────────────────────────────────────────────┼──────────────┘
                                                   │  WebSocket
                                                   ▼
┌─────────────────────────────────────────────────────────────────┐
│                     DESKTOP AGENT                               │
│                                                                 │
│  ┌──────────────┐  ┌──────────────┐  ┌──────────────────────┐  │
│  │  App Control  │  │  System      │  │  File Search         │  │
│  │  (open apps)  │  │  Monitor     │  │  (Desktop/Docs/DL)   │  │
│  └──────────────┘  └──────────────┘  └──────────────────────┘  │
│  ┌──────────────┐  ┌──────────────────────────────────────────┐ │
│  │  Screenshot   │  │  WebSocket Client (auto-reconnect)      │ │
│  │  Capture      │  │  Receives commands, sends responses     │ │
│  └──────────────┘  └──────────────────────────────────────────┘ │
└─────────────────────────────────────────────────────────────────┘
```

---

## Project Structure

```
AI ASSISTANT/
│
├── backend/                          # FastAPI Backend Server
│   ├── main.py                       # Application entry point (runs Uvicorn on port 8000)
│   ├── database.py                   # SQLAlchemy engine, session, and Base setup (SQLite)
│   ├── models.py                     # ORM models: User, Device, CommandLog
│   ├── schemas.py                    # Pydantic models for request/response validation
│   ├── auth.py                       # Password hashing (bcrypt) & JWT token generation
│   ├── auth_routes.py                # POST /auth/register, POST /auth/login
│   ├── device_routes.py              # POST /devices/register (JWT protected)
│   ├── command_routes.py             # POST /command & WebSocket /ws/agent/{device_id}
│   ├── dependencies.py               # FastAPI dependency: extracts current user from JWT
│   ├── websocket_manager.py          # Manages WebSocket connections & request/response matching
│   ├── agent_client.py               # Legacy mock agent client (unused in WebSocket mode)
│   ├── logger.py                     # RotatingFileHandler setup → logs/api.log
│   ├── download_swagger.py           # Downloads Swagger UI static files for offline docs
│   ├── test_ai.py                    # Test script for the AI engine
│   ├── requirements.txt              # Backend Python dependencies
│   ├── .env.example                  # Environment variable template (copy to .env)
│   ├── .env                          # Your actual config (git-ignored, contains API keys)
│   │
│   ├── ai/                           # AI Engine — Natural Language Processing
│   │   ├── command_parser.py         # Entry point: takes user text, returns validated JSON
│   │   ├── llm_manager.py            # Orchestrator: picks provider, handles fallback
│   │   ├── prompt_manager.py         # Stores system prompts for different AI personas
│   │   ├── command_validator.py      # Validates LLM output against action whitelist
│   │   ├── exceptions.py             # Custom exceptions (ProviderConnectionError, etc.)
│   │   └── providers/                # LLM Provider Implementations
│   │       ├── base_provider.py      # Abstract base class — all providers implement this
│   │       ├── ollama_provider.py    # Local Ollama (free, runs on your machine)
│   │       ├── groq_provider.py      # Groq Cloud API
│   │       ├── openai_provider.py    # OpenAI API (GPT-4o, etc.)
│   │       └── gemini_provider.py    # Google Gemini API
│   │
│   ├── logs/                         # Log files directory
│   │   └── api.log                   # Main log file (rotating, 5MB × 3 backups)
│   │
│   └── static/                       # Swagger UI static assets
│       ├── swagger-ui-bundle.js      # Downloaded via download_swagger.py
│       └── swagger-ui.css
│
├── desktop_agent/                    # Desktop Agent (runs on target machine)
│   ├── main.py                       # Entry point: interactive / single-shot / server mode
│   ├── command_handler.py            # Routes incoming commands to the right module
│   ├── websocket_client.py           # WebSocket client with automatic reconnection
│   ├── app_control.py                # Opens desktop applications (Chrome, VSCode, etc.)
│   ├── system_monitor.py             # Collects CPU, RAM, Disk, Battery stats via psutil
│   ├── screenshot.py                 # Captures full-screen screenshots via pyautogui
│   ├── file_search.py                # Recursive file search in Desktop/Documents/Downloads
│   └── requirements.txt              # Agent Python dependencies
│
├── scripts/                          # CLI Management Tools
│   └── ai-assistant.sh               # Simple Bash script for setup/start/stop/status/logs
│
├── .gitignore                        # Git ignore rules
└── README.md                         # This file
```

---

## Features

### Backend Server
- **User Authentication** — Register and login with bcrypt password hashing and JWT tokens (7-day expiry)
- **Device Management** — Register multiple desktop agents per user, each with unique device ID and secure token
- **Real-time WebSocket Communication** — Bidirectional command/response between server and agent, with UUID-based request correlation and configurable timeout (30s default)
- **AI Natural Language Parsing** — Converts plain English into structured JSON commands using LLMs
- **Provider Fallback System** — If the primary LLM provider fails (e.g., Ollama is offline), automatically switches to the configured fallback provider (e.g., Groq)
- **Command Audit Logging** — Every command and its response is stored in the database with timestamps and status
- **Swagger UI** — Self-hosted interactive API documentation at `/docs`
- **Rotating File Logs** — 5MB per file with 3 backup files retained

### Desktop Agent
- **Application Control** — Open Chrome, VS Code, Notepad, or File Explorer
- **System Monitoring** — Real-time CPU usage, RAM (total/used/available), disk usage, battery percentage and time remaining
- **Screenshot Capture** — Full-screen capture saved with timestamped filenames (`screenshot_YYYY_MM_DD_HH_MM_SS.png`)
- **File Search** — Case-insensitive recursive search across Desktop, Documents, and Downloads directories
- **Auto-Reconnect** — If the WebSocket connection drops, the agent automatically retries every 5 seconds
- **Three Operating Modes** — Interactive CLI mode, single-shot JSON mode, and WebSocket server mode

### AI Engine
- **4 LLM Providers** — Ollama (local/free), Groq (cloud/free tier), OpenAI (cloud/paid), Google Gemini (cloud/free tier)
- **Automatic Fallback** — Configurable primary + fallback provider for high availability
- **Security Whitelist** — Only 4 allowed actions can be generated; prevents LLM hallucination of dangerous commands
- **Lazy Provider Initialization** — Only creates provider instances when they're actually needed
- **Prompt Management** — Centralized system prompts separated from business logic
- **JSON Cleanup** — Automatically strips markdown code blocks from LLM output before parsing

---

## Tech Stack

| Component | Technology | Purpose |
|-----------|-----------|---------|
| Backend Framework | FastAPI 0.100+ | REST API + WebSocket server |
| ASGI Server | Uvicorn | Runs the FastAPI application |
| Database | SQLite + SQLAlchemy 2.0+ | Data persistence with ORM |
| Authentication | JWT (python-jose) + bcrypt (passlib) | Secure user auth |
| Real-time Communication | WebSockets (websockets library) | Agent ↔ Server messaging |
| AI - Local | Ollama | Free local LLM inference |
| AI - Cloud | Groq, OpenAI, Google Gemini | Cloud LLM APIs |
| System Monitoring | psutil | CPU, RAM, disk, battery stats |
| Screenshots | pyautogui | Screen capture |
| Configuration | python-dotenv | Environment variable management |
| API Docs | Swagger UI (self-hosted) | Interactive API explorer |

---

## Prerequisites

- **Python 3.10+**
- **pip** (Python package manager)
- **Bash shell** (for CLI script — Linux / macOS / WSL)
- **At least one AI provider:**
  - [Ollama](https://ollama.ai/) installed locally (free, recommended for beginners), OR
  - [Groq](https://console.groq.com/) API key (free tier available), OR
  - [OpenAI](https://platform.openai.com/) API key (paid), OR
  - [Google Gemini](https://aistudio.google.com/) API key (free tier available)

---

## Setup & Installation

### Option 1: Using the CLI Script (Linux / macOS / WSL)

```bash
# Make the script executable (only needed once)
chmod +x scripts/ai-assistant.sh

# Run setup — creates virtual environment and installs all dependencies
./scripts/ai-assistant.sh setup

# Edit the config file and add your API keys
nano backend/.env

# Start the server
./scripts/ai-assistant.sh start
```

### Option 2: Manual Setup

```bash
# Create virtual environment
python3 -m venv venv
source venv/bin/activate       # Linux/macOS
# .\venv\Scripts\activate      # Windows PowerShell

# Install backend dependencies
pip install -r backend/requirements.txt

# Install desktop agent dependencies
pip install -r desktop_agent/requirements.txt

# Copy the env template and add your API keys
cp backend/.env.example backend/.env
nano backend/.env

# Download Swagger UI assets (optional, for offline API docs)
cd backend && python download_swagger.py && cd ..

# Start the server
cd backend
python main.py
# Server starts at http://0.0.0.0:8000
```

---

## CLI Script Reference

The project includes a simple Bash script at `scripts/ai-assistant.sh` for managing the backend server.

| Command | What it does |
|---------|-------------|
| `./scripts/ai-assistant.sh setup` | Creates venv and installs all dependencies |
| `./scripts/ai-assistant.sh start` | Starts the backend server in the background |
| `./scripts/ai-assistant.sh stop` | Stops the backend server |
| `./scripts/ai-assistant.sh restart` | Stops then starts the server |
| `./scripts/ai-assistant.sh status` | Checks if the server is running |
| `./scripts/ai-assistant.sh logs` | Shows live server logs (Ctrl+C to exit) |
| `./scripts/ai-assistant.sh help` | Shows all available commands |

**Example workflow:**
```bash
./scripts/ai-assistant.sh setup      # One-time setup
./scripts/ai-assistant.sh start      # Start the server
./scripts/ai-assistant.sh status     # Check if it's running
./scripts/ai-assistant.sh logs       # Watch logs (Ctrl+C to stop)
./scripts/ai-assistant.sh stop       # Stop the server
```

> **Note:** The CLI script works on Linux, macOS, and WSL. On native Windows, use the manual setup method.

---

## Configuration

All configuration is done through `backend/.env`. Copy from the template:

```bash
cp backend/.env.example backend/.env
```

### Environment Variables

| Variable | Default | Description |
|----------|---------|-------------|
| `DEFAULT_PROVIDER` | `ollama` | Primary AI provider: `ollama`, `groq`, `openai`, or `gemini` |
| `FALLBACK_PROVIDER` | `groq` | Backup provider if primary fails (leave blank to disable) |
| `OLLAMA_HOST` | `http://localhost:11434` | Ollama server URL |
| `OLLAMA_MODEL` | `llama3` | Model to use with Ollama |
| `GROQ_API_KEY` | — | Your Groq API key |
| `GROQ_MODEL` | `llama-3.3-70b-versatile` | Model to use with Groq |
| `OPENAI_API_KEY` | — | Your OpenAI API key |
| `OPENAI_MODEL` | `gpt-4o` | Model to use with OpenAI |
| `GEMINI_API_KEY` | — | Your Google Gemini API key |
| `GEMINI_MODEL` | `gemini-2.5-pro` | Model to use with Gemini |

### Setting Up Each Provider

**Ollama (Local, Free):**
1. Install from [ollama.ai](https://ollama.ai/)
2. Pull a model: `ollama pull llama3`
3. Set `DEFAULT_PROVIDER=ollama` in `.env`

**Groq (Cloud, Free Tier):**
1. Get an API key from [console.groq.com](https://console.groq.com/)
2. Set `DEFAULT_PROVIDER=groq` and `GROQ_API_KEY=your_key` in `.env`

**OpenAI (Cloud, Paid):**
1. Get an API key from [platform.openai.com](https://platform.openai.com/)
2. Set `DEFAULT_PROVIDER=openai` and `OPENAI_API_KEY=your_key` in `.env`

**Google Gemini (Cloud, Free Tier):**
1. Get an API key from [aistudio.google.com](https://aistudio.google.com/)
2. Set `DEFAULT_PROVIDER=gemini` and `GEMINI_API_KEY=your_key` in `.env`

---

## API Reference

The backend runs at `http://localhost:8000`. Interactive docs are available at `http://localhost:8000/docs`.

### Authentication Endpoints

| Method | Endpoint | Description | Auth Required |
|--------|----------|-------------|---------------|
| `POST` | `/auth/register` | Register a new user | No |
| `POST` | `/auth/login` | Login and receive JWT token | No |

**Register a user:**
```bash
curl -X POST http://localhost:8000/auth/register \
  -H "Content-Type: application/json" \
  -d '{"username": "john", "email": "john@example.com", "password": "secret123"}'
```

**Login:**
```bash
curl -X POST http://localhost:8000/auth/login \
  -d "username=john@example.com&password=secret123"
```
Returns: `{ "access_token": "eyJ...", "token_type": "bearer" }`

### Device Management

| Method | Endpoint | Description | Auth Required |
|--------|----------|-------------|---------------|
| `POST` | `/devices/register` | Register a new device | Yes (JWT) |

**Register a device:**
```bash
curl -X POST http://localhost:8000/devices/register \
  -H "Authorization: Bearer YOUR_JWT_TOKEN" \
  -H "Content-Type: application/json" \
  -d '{"device_name": "My Laptop"}'
```
Returns: `{ "device_id": "DEV_ABC12345", "device_token": "..." }`

> Save the `device_id` and `device_token` — you need them to start the desktop agent.

### Command Execution

| Method | Endpoint | Description | Auth Required |
|--------|----------|-------------|---------------|
| `POST` | `/command` | Send a command to a device | Yes (JWT) |
| `WS` | `/ws/agent/{device_id}?token={device_token}` | Agent WebSocket connection | Yes (Token) |

**Send a command:**
```bash
curl -X POST http://localhost:8000/command \
  -H "Authorization: Bearer YOUR_JWT_TOKEN" \
  -H "Content-Type: application/json" \
  -d '{
    "device_id": "DEV_ABC12345",
    "command": {
      "action": "get_system_status"
    }
  }'
```

### Supported Actions

| Action | Required Fields | Description |
|--------|----------------|-------------|
| `open_app` | `application` (chrome, vscode, notepad, explorer) | Opens a desktop application |
| `get_system_status` | — | Returns CPU, RAM, Disk, and Battery info |
| `take_screenshot` | — | Captures and saves a full-screen screenshot |
| `search_file` | `query` | Searches for files matching the query |

**Examples:**
```json
{ "action": "open_app", "application": "chrome" }
{ "action": "get_system_status" }
{ "action": "take_screenshot" }
{ "action": "search_file", "query": "DBMS notes" }
```

---

## Desktop Agent

The desktop agent runs on the machine you want to control remotely.

### Operating Modes

**Interactive Mode** (for testing):
```bash
cd desktop_agent
python main.py
# Type JSON commands like: {"action": "get_system_status"}
# Type 'exit' to quit
```

**Single-Shot Mode** (run one command):
```bash
cd desktop_agent
python main.py '{"action": "take_screenshot"}'
```

**Server Mode** (connects to backend via WebSocket):
```bash
cd desktop_agent
python main.py --server DEV_ABC12345 your-device-token
```

### Supported Applications

The agent can open these applications (Windows):

| Friendly Name | Executable |
|--------------|-----------|
| `chrome` | `C:\Program Files\Google\Chrome\Application\chrome.exe` |
| `vscode` | `code` (must be in PATH) |
| `notepad` | `notepad.exe` (built-in) |
| `explorer` | `explorer.exe` (built-in) |

### File Search

Searches recursively in:
- `~/Desktop`
- `~/Documents`
- `~/Downloads`

Matching is case-insensitive and based on filename substring.

### Screenshots

Saved to `desktop_agent/screenshots/` with filenames like:
```
screenshot_2025_06_15_14_30_45.png
```

---

## AI Engine

The AI engine is the brain of the system. It converts natural language into structured, validated JSON commands.

### Processing Pipeline

```
User Text
    → CommandParser.parse_command()
        → PromptManager.get_prompt("command_interpreter")  # Gets system instructions
        → LLMManager.generate_response()                   # Sends to LLM
            → Primary Provider (e.g., Ollama)
            → [If fails] → Fallback Provider (e.g., Groq)
        → CommandValidator.validate_llm_json()             # Security check
    → Validated JSON payload
```

### Example Input/Output

**User says:**
> "Open VS Code and then search for DBMS notes."

**AI generates:**
```json
{
    "steps": [
        {
            "action": "open_app",
            "application": "vscode"
        },
        {
            "action": "search_file",
            "query": "DBMS notes"
        }
    ]
}
```

### Security Whitelist

The `CommandValidator` enforces strict rules:
- **Only 4 actions are allowed:** `open_app`, `get_system_status`, `take_screenshot`, `search_file`
- Required fields are validated for each action type
- Any action not in the whitelist is rejected — prevents the LLM from hallucinating dangerous commands
- Markdown code blocks in LLM output are automatically stripped before parsing

### Provider Fallback

If the primary provider fails (e.g., local Ollama server is offline), the system automatically tries the fallback provider:

```
Request → Ollama (offline) → FAIL → Groq (cloud) → SUCCESS → Response
```

If both fail, a `ProviderConnectionError` is raised.

---

## Database Schema

The application uses **SQLite** via SQLAlchemy. The database file (`backend/sqlite.db`) is **created automatically** on first server start — no manual initialization needed.

`Base.metadata.create_all(bind=engine)` in `main.py` handles table creation.

### Users Table

| Column | Type | Constraints |
|--------|------|-------------|
| `id` | Integer | Primary key, auto-increment |
| `username` | String | Unique, indexed |
| `email` | String | Unique, indexed |
| `hashed_password` | String | bcrypt hash, not null |
| `created_at` | DateTime | Defaults to current time |

### Devices Table

| Column | Type | Constraints |
|--------|------|-------------|
| `id` | Integer | Primary key |
| `user_id` | Integer | Foreign key → users.id |
| `device_name` | String | Not null |
| `device_id` | String | Unique, indexed (e.g., `DEV_ABC12345`) |
| `device_token` | String | Secure token (32 bytes, URL-safe) |
| `status` | String | `online` or `offline` |
| `last_seen` | DateTime | Last connection time |

### Commands Table

| Column | Type | Constraints |
|--------|------|-------------|
| `id` | Integer | Primary key |
| `user_id` | Integer | Foreign key → users.id |
| `device_id` | String | Foreign key → devices.device_id |
| `command_data` | Text | JSON string of the sent command |
| `response_data` | Text | JSON string of the response |
| `status` | String | `pending`, `success`, `error`, or `timeout` |
| `timestamp` | DateTime | Defaults to current time |

---

## Logging

### Backend

- **Log file:** `backend/logs/api.log`
- **Format:** `YYYY-MM-DD HH:MM:SS | LEVEL    | logger_name | message`
- **Rotation:** 5MB per file, keeps 3 backup files (`api.log.1`, `api.log.2`, `api.log.3`)
- **Output:** Logs to both file and console simultaneously
- **Logger name:** `backend_api`

### Desktop Agent

- **Console logging:** Uses Python's `logging.basicConfig()` with INFO level
- **Logger name:** `DesktopAgent`
- **When started via CLI script:** stdout/stderr are redirected to `backend/logs/agent.log`

### Viewing Logs

```bash
# Using the CLI script
./scripts/ai-assistant.sh logs

# Or directly
tail -f backend/logs/api.log
```

---

## Security

### Authentication Flow

1. User registers with username, email, and password
2. Password is hashed using **bcrypt** (via passlib) — never stored in plaintext
3. User logs in and receives a **JWT access token** (valid for 7 days)
4. JWT is required for all protected endpoints (device registration, command execution)
5. Desktop agents authenticate separately using a **device token** on WebSocket connection

### Key Security Features

- **Bcrypt password hashing** — Resistant to rainbow table and brute force attacks
- **JWT tokens** — Stateless authentication with configurable expiry
- **Device tokens** — 32-byte cryptographically secure tokens (`secrets.token_urlsafe`)
- **Ownership verification** — Users can only send commands to their own registered devices
- **AI action whitelist** — Only 4 pre-approved actions can be generated; blocks arbitrary code execution
- **Environment-based secrets** — API keys stored in `.env` (git-ignored), not in source code

### Important for Production

> ⚠️ The default JWT secret key (`super-secret-development-key`) is for **development only**. Set a proper `JWT_SECRET_KEY` environment variable before deploying.

---

## Troubleshooting

### Backend won't start
- Check if port 8000 is already in use: `lsof -i :8000` (Linux/macOS) or `netstat -ano | findstr :8000` (Windows)
- Check logs: `tail -50 backend/logs/api.log`
- Make sure dependencies are installed: `pip install -r backend/requirements.txt`

### Agent can't connect to backend
- Make sure the backend server is running first
- Verify `device_id` and `device_token` are correct (from the `/devices/register` response)
- Check the WebSocket URL: `ws://localhost:8000/ws/agent/{device_id}`

### AI commands not working
- Make sure at least one AI provider is configured in `backend/.env`
- If using Ollama, check it's running: `ollama list`
- If using cloud providers, verify your API keys are valid and have quota
- Set a `FALLBACK_PROVIDER` for reliability

### "Module not found" errors
```bash
# Re-run setup
./scripts/ai-assistant.sh setup

# Or manually reinstall
source venv/bin/activate
pip install -r backend/requirements.txt
pip install -r desktop_agent/requirements.txt
```

### Database issues
The database auto-creates on first start. To reset it:
```bash
rm backend/sqlite.db
# Restart — tables will be recreated automatically
./scripts/ai-assistant.sh restart
```

---

## License

MIT License
