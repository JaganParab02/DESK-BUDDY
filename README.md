# DeskBuddy — AI Remote Desktop Assistant

DeskBuddy is a Python prototype for interacting with your own registered computer through a FastAPI backend and a visible desktop agent. It combines structured remote commands, multi-step natural-language planning, device-scoped WebSockets and a narrow action allowlist.

> Development prototype. Remote actions require explicit local approval in the desktop agent. Do not expose the API publicly without additional security review, rate limiting and TLS. No production or Windows end-to-end validation is claimed.

## Architecture

The web workspace supports sign-in, account-scoped conversations, explicit plan review, device enrollment, workflow history, memory and schedules. The dashboard, workflow steps, device presence and schedules refresh from the API while the tab is visible. The **Notifications** screen shows account activity from the last 30 days, with unread counts, category preferences and optional browser alerts. See the [web review guide](docs/WEB_SETUP.md) for disposable startup commands, browser checks and screenshots.

### v3.0 assistant API

All assistant endpoints require a current user bearer token. The development OpenAPI document describes request schemas. Render assistant answers as plain text. Keep continuation and result tokens private and send them in request bodies.

| Client operation | Endpoint and contract |
|---|---|
| Start or continue a conversation | `POST /assistant/turn` with `message`, optional `device_id`, previous `context`, and up to six client-selected `recent_messages` (2,400 characters total). The response includes `conversation_id`, a new context token, intent, answer, summary and any proposed plan or schedule. Keep a separate token per conversation. |
| Review and submit a desktop plan | Display the device and every typed step. On user confirmation, `POST /assistant/plans/submit` with `{"device_id":"…","plan":{"steps":[{"action":"get_system_status"}]}}` and a stable `Idempotency-Key` for that submission. The synchronous reply includes workflow status and may include a five-minute `result_context` for a follow-up about available RAM. PostgreSQL also supports `Prefer: respond-async`. Use the workflow ID with `GET /workflows/{id}` to track progress. |
| Discover and invoke typed tools | `GET /assistant/tools` returns input and output schemas, side effects, permissions, approvals and deadlines. `POST /assistant/tools/{name}` accepts the typed arguments as its body. Results use a `result` envelope. Desktop tools return reviewable plans. |
| Configure memory | `GET` or `PUT /assistant/memory/settings` with `enabled` and `retention_days` (1–365). Defaults are disabled and 30 days. |
| Manage notes | `POST /assistant/memory` with `category`, `value` and optional `importance` (1–5). `GET` lists, `PUT /{id}` edits, `DELETE /{id}` erases one, and `DELETE /assistant/memory` clears all. `GET /assistant/memory/export` returns active notes and proposals. |
| Retrieve and review | Under `/assistant/memory`, `POST /search` accepts `{"text":"browser"}`. `POST /proposals` accepts a note, and `POST /proposals/workflows/{workflow_id}` proposes a terminal workflow summary. List pending entries with the memory list. `POST /{id}/accept` accepts and `DELETE /{id}` rejects. |
| Manage schedules | `GET` and `POST /assistant/schedules` list and create. `PUT /{id}` replaces the specification, `POST /{id}/pause` and `/resume` change its state, and `DELETE /{id}` cancels it. Paths are relative to the schedules collection. |
| Read due tasks | Poll `GET /assistant/schedules/{id}/history`. A workflow review includes the count of pending workflows at the due time. To submit an eligible desktop proposal, explicitly call `POST /assistant/schedules/{id}/occurrences/{occurrence}/submit`. The desktop agent prompts locally. |

A weekly reminder body can look like this:

```json
{"kind":"reminder","label":"Review pending workflows","start":"2027-01-04T09:00","zone":"Asia/Kolkata","recurrence":"weekly","interval":1,"count":12}
```

Use a future local start time and an IANA zone. Supported kinds are `reminder`, `workflow_review` and `desktop`. Desktop specifications also require an owned device and an allowlisted command. Repetition ends after the specified count, including missed occurrences.

Memory labels are user-selected preferences, facts, corrections, decisions, routines or project information. Use the dedicated schedule specification to store future task inputs. Each turn controls disclosure of retrieved notes through `share_relevant_memories`, which defaults to false. The configured provider receives the current message and any recent messages the client explicitly supplies. A client that retains transcripts or exports must offer its own deletion controls.

```mermaid
flowchart TD
    Client[Authenticated REST client] --> API[FastAPI routes]
    API --> Auth[Ownership verification]
    Auth --> Structured[Structured command]
    Auth --> AI[LLM planner]
    AI --> Validate[Shared strict command schema]
    Validate --> Workflow[Bounded sequential workflow]
    Structured --> Session[WebSocket session manager]
    Workflow --> Session
    Session <-->|Request ID and result| Agent[Visible desktop agent]
    Agent --> Consent[Local user approval]
    Consent --> Tools[Allowlisted local tools]
    Session --> Audit[Redacted command audit]
    Auth --> DB[(SQLite)]
    Audit --> DB
```

### Core capabilities

- Register users, authenticate with bcrypt and 30-minute JWTs, enroll devices and enforce ownership.
- Correlate responses to the authenticated device and exact socket session; reject duplicate connections.
- Execute structured requests or plans of one to five steps. Stop on timeout, denial or uncertain outcome. No automatic replay of side effects.
- Plan actions using Ollama, Groq, OpenAI or Gemini. Local-to-cloud fallback is disabled unless explicitly enabled.
- Independently validate actions on the desktop and display each request for local confirmation.
- Open Chrome, VS Code, Notepad or Explorer; read system status; search filenames in common directories; capture screenshots locally.
- Maintain connection heartbeats, bounded pending requests and redacted action/status audit records.

## Repository layout

```text
backend/
  ai/                    # Parser, provider adapters, prompts, validation
  auth.py                # JWT and password hashing
  auth_routes.py         # Registration/login
  command_routes.py      # REST and agent WebSocket endpoints
  command_service.py     # Device authentication, ownership and presence
  config.py              # Environment loading and secret validation
  device_credentials.py  # Device token hashing
  device_routes.py       # Enrollment
  inference_service.py   # Bounded background-thread inference
  schemas.py             # Shared strict schemas
  websocket_manager.py   # Connection state and response correlation
  workflow_service.py    # Sequential plan execution
  workflow_store.py      # Reservation, durable transitions and recovery
  workflow_routes.py     # Authenticated workflow history
  migrations.py          # Versioned SQLite schema changes
  tests/                 # Unit and simulated API integration tests
  main.py                # API entry point and lifecycle
 desktop_agent/
  protocol.py            # Independent agent validation and TLS policy
  websocket_client.py    # Connection, heartbeat, approval
  command_handler.py     # Local command routing
  app_control.py, file_search.py, screenshot.py, system_monitor.py
 scripts/ai-assistant.sh
```

## Setup

Use Python 3.10 or later (3.11 recommended). The agent's application registry currently targets Windows. The backend can run on any supported Python platform.

### POSIX / WSL backend helper

```bash
bash scripts/ai-assistant.sh setup
bash scripts/ai-assistant.sh start
```

The setup script creates a virtual environment and generates a JWT key when one is absent. The server binds to loopback by default.

### Manual setup

From the repository root, create and activate a virtual environment appropriate to your OS:

```bash
python -m venv venv
```

PowerShell: `venv\Scripts\Activate.ps1`. POSIX: `source venv/bin/activate`.

```bash
python -m pip install -r backend/requirements.txt
python -m pip install -r desktop_agent/requirements.txt
python -c "import secrets; print(secrets.token_urlsafe(48))"
```

Copy `backend/.env.example` to `backend/.env`. Set `JWT_SECRET_KEY` to your generated value. Never commit `.env`. Configure an available model/provider; Ollama is the default. From `backend/`:

```bash
python -m serve
```

Open [API documentation](http://127.0.0.1:8000/docs). Offline Swagger assets are optional. If desired, run `python download_swagger.py` from `backend/` before starting the server.

## API

| Method | Endpoint | Authentication |
|---|---|---|
| GET | `/health`, `/health/live`, `/health/ready` | None |
| POST | `/auth/register` | None. Enabled by default in development. |
| POST | `/auth/login` | Username/email and password form |
| POST | `/auth/logout` | User JWT. Revokes all user access tokens. |
| GET | `/devices` | User JWT. Lists only the caller's devices. |
| POST | `/devices/register` | User JWT |
| POST | `/devices/{device_id}/rotate` | Owner JWT. Returns a fresh device token once. |
| DELETE | `/devices/{device_id}` | Owner JWT. Revokes the device and closes its session. |
| POST | `/command` | User JWT and device ownership |
| POST | `/command/natural` | User JWT and device ownership |
| GET | `/workflows` | User JWT |
| GET | `/workflows/{workflow_id}` | User JWT and workflow ownership |
| GET | `/ops/metrics` | User JWT |
| DELETE | `/workflows/{workflow_id}` | Owner JWT. Cancels before planning is durably committed in PostgreSQL mode. |
| WS | `/ws/agent/{device_id}` | Device bearer token header |

Use Swagger UI to register a user (password: at least 10 characters, at most 72 UTF-8 bytes), log in and authorize protected endpoints. Register your own device. Save the returned device ID and token securely.

Start the agent from the `desktop_agent/` directory in a visible terminal on the registered computer:

```bash
python main.py --server DEV_YOUR_DEVICE_ID
```

Enter the device token at the hidden prompt. Do not pass the token as a command-line argument. The agent will prompt for local approval before each remote action. Requests that expire before approval are not executed.

For a same-machine demo the default agent endpoint is `ws://localhost:8000/ws/agent/`. Remote use requires an explicit `DESKBUDDY_WS_URL` using `wss://` with a trusted certificate. See the [HTTPS and Docker runbook](DEPLOYMENT.md) for production setup.

Log in again after upgrading from v2.2. A logout invalidates the account's outstanding JWTs. Device credentials remain separate. List your devices with `GET /devices?limit=50` and pass the returned `next_after` as `after` to continue. Rotation and revocation disconnect the existing socket and invalidate the previous token. Restart the agent with the rotated token, or re-enroll a revoked device. A dispatched command interrupted by either operation has an unknown outcome if no valid result was already accepted.

### Structured command example

Use your registered device ID in `POST /command`:

```json
{"device_id":"DEV_YOUR_DEVICE_ID","command":{"action":"get_system_status"}}
```

### Natural language example

Use `POST /command/natural`:

```json
{"device_id":"DEV_YOUR_DEVICE_ID","text":"Check my system status, then open Chrome","continue_on_error":false}
```

The backend validates the generated plan and executes permitted steps sequentially. Each step returns an individual status. `continue_on_error` can allow subsequent steps after an ordinary failure, but a timeout, denial or unknown execution outcome always stops the plan. A successful response does not imply the application is production-ready.

### Durable workflow history

Supply a unique `Idempotency-Key` header when submitting a command you may need to retry. The initial successful response includes `workflow_id` and `workflow_status` alongside the existing fields. A matching repeat returns only those two fields. A changed request using the same scoped key returns HTTP 409. Submission errors after reservation include the ID in `X-Workflow-ID` when available.

Use `GET /workflows?limit=20&offset=0&status=succeeded` with your JWT. The optional `device_id` filter accepts your own devices. Page size is 1 to 100 and offset is 0 to 100000. Fetch an item's ordered steps with `GET /workflows/{workflow_id}`. History contains safe action metadata. Full results are available in the original response only.

PostgreSQL mode also accepts `Prefer: respond-async` on both command endpoints. A `202` response includes the workflow ID and a `Location` link for polling. Requests without that preference continue to wait for the existing synchronous result format when available. If a wait ends after acceptance, the response carries a workflow ID so clients can check history. Cancellation is owner-scoped and returns `409` once the workflow passes the cancellation boundary.

Before upgrading, verify a private SQLite backup. The next startup migrates SQLite and reconciles unfinished work without dispatch. See [backup and upgrade procedures](DEPLOYMENT.md) and [workflow states and 30-day retention](ARCHITECTURE.md).

### Supported actions

| Action | Parameters | Behavior |
|---|---|---|
| `open_app` | `application`: chrome, vscode, notepad, explorer | Launch predefined application |
| `get_system_status` | None | CPU, memory, disk and battery info |
| `search_file` | `query`: 1–200 characters | Filename search in configured common directories |
| `take_screenshot` | None | Save screenshot locally; return path only |

There is no arbitrary shell command, remote screenshot transfer, hidden agent mode, file-content upload or automatic execution without local consent.

## Tests

```bash
python -m pip install -r backend/requirements-dev.txt
cd backend
python -m pytest -q --timeout=30 tests
```

The tests use simulated sockets and mocked inference. GitHub Actions runs core tests on push and pull request. A real Windows agent and live model endpoints must be tested separately.

## Security and current limitations

- Start with a fresh development database or back up the original before upgrading; legacy device tokens are hashed during startup. Rotate credentials if old databases or logs were exposed.
- SQLite runs one backend process. PostgreSQL supports separate API, gateway and worker replicas through the [scalable deployment](DEPLOYMENT.md).
- Historical logs are not scrubbed by this upgrade. New audit records omit prompt text, filenames and full responses.
- Access tokens expire and can be revoked through logout. Clients sign in again for a new token. Device revocation is available through the API.
- SQLite limits are process-local. PostgreSQL quotas are shared across replicas. See [configuration and limits](DEPLOYMENT.md) for details.
- Provider SDK calls and model availability require live verification. The inference deadline bounds the HTTP wait. A running SDK thread may finish later.
- Screenshot capture and file lookup may reveal private data; they require local approval. No screen image is transmitted.

See the [deployment and recovery runbook](DEPLOYMENT.md) for production setup and verification steps.
