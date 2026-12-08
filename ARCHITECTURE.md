# DeskBuddy v2.3 architecture

FastAPI runs one worker. REST users authenticate with JWTs. Device enrollment stores a token hash. Device WebSockets authenticate by bearer header. The WebSocket manager owns live connections, request deadlines, capacity limits and futures bound to a specific device and socket. A reconnect establishes a new session.

## Authentication and session lifecycle

PyJWT accepts HS256 with a configured signing key and requires the DeskBuddy issuer, API audience, user ID, issuance time, validity window and user credential version. Each authenticated request resolves the account and checks its version. Logout changes that version atomically and invalidates outstanding JWTs for the account. Passwords retain existing bcrypt hashes. User and device credentials have independent lifecycles.

Device listings and credential changes are owner-scoped. Rotation replaces the stored digest. Revocation also timestamps the device record and blocks its use while preserving references in history. Accepting sockets, sending envelopes, processing replies and changing a device credential share a bounded set of device locks. A committed credential change detaches the affected socket before releasing its lock. Pending requests resolve as unknown and later steps stop. A known terminal result accepted before the credential change keeps its recorded outcome. The native agent checks both expiry and connection state after visible approval.

## Ingress and operation

The production entry point binds Uvicorn to loopback. In Compose, Caddy supplies HTTPS/WSS and trusted client metadata on the shared network namespace. The production application checks scheme and host, and cross-origin browser access requires explicit HTTPS origins. Body buffering, the body-read deadline, HTTP and socket concurrency, socket idle time and age, and bounded per-minute quota tables limit request costs. Uvicorn also bounds WebSocket frames and queues. Production registration and docs are closed by default.

The log stream contains JSON metadata with server-generated request IDs and workflow or session IDs where applicable. Detailed provider errors and command payloads stay out of logs. Public liveness reports process health. Readiness depends on completed startup reconciliation and a successful schema query. Authenticated metrics expose aggregate in-memory counters and gauges. See [configuration and recovery](DEPLOYMENT.md) for deployment settings.

| Module | Responsibility |
|---|---|
| auth, dependencies, device_routes, command_service | Authenticate, enroll, check ownership and update presence |
| command_routes, inference_service, ai/ | Reserve submissions, validate input, plan off the event loop and pin the authorized session |
| workflow_service, workflow_store | Sequence validated actions and commit each lifecycle transition |
| migrations, database, models | SQLite schema, foreign keys and short-lived transactions |
| workflow_routes | Owner-filtered history projections |
| websocket_manager | Match terminal responses to the dispatched request and authenticated socket |
| protection, logger, serve | Request admission, bounded rate state, observability and ASGI runtime settings |
| db_backup | Consistent SQLite snapshots, integrity verification and restore into a new file |
| desktop_agent/protocol, websocket_client, command_handler | Validate action and expiry, prompt visibly, check expiry again and run the allowlisted tool |

## Submission and retention

Both command endpoints optionally accept an Idempotency-Key of 1–128 ASCII letters, digits, dots, underscores, tildes or hyphens. Use a fresh random key per intended submission. SQLite enforces uniqueness across owner, operation and key digest. Each workflow row is its own reservation. Reservation and conflict detection occur before inference, including for an offline device. A domain-separated HMAC derived from the application secret fingerprints canonical validated JSON, including the device and policy. Rotating the secret can cause old keyed submissions to return conflict. Omitted keys create independent submissions.

A matching retry returns the workflow ID and current durable status even when the device has gone offline. Changed input with the same scoped key returns 409. Failed planning closes the reservation. Terminal history and its reservation expire together 30 days after completion. Startup and submission remove expired rows and their steps. A key reused after removal can create a new execution. The separate v2.1 command audit retains its original retention behavior.

## State transitions

| Event | Workflow | Steps |
|---|---|---|
| Reserve submission | queued | No steps |
| Commit validated plan | queued → running | One to five ordered pending rows |
| Commit request ID before socket I/O | running | First eligible pending step → dispatching |
| Valid success or ordinary error | running until stopping or exhaustion | dispatching → succeeded or failed |
| Explicit denial | denied | Current step denied, remaining pending steps skipped |
| Timeout, disconnect or invalid response after dispatch | outcome_unknown | Current step outcome_unknown, remaining pending steps skipped |
| Planning or preflight rejection | failed | No dispatched steps |
| Startup with an incomplete reservation or between steps | interrupted | Pending steps skipped |
| Startup with unresolved dispatch marker | outcome_unknown | Marker closed as unknown, pending steps skipped |

Only an ordinary step error can continue under the submitted policy. A finished workflow containing an ordinary error has durable status failed even if later steps succeed. The original natural-command response can report partial. Closing the last step and the workflow is atomic. Terminal states are immutable. New workflow timestamps use UTC.

The database serializes brief lifecycle writes with BEGIN IMMEDIATE. A dispatch transaction writes the step's actual wire request ID and its redacted command audit. The result transaction checks the step and request ID, records the outcome and closes or advances the workflow. No transaction spans inference, socket I/O or user approval. The desktop and database cannot commit atomically. A crash on either side of the send can leave the same durable marker. Startup reconciles before serving and never emits a command. A persistent storage outage can leave a marker pending until storage recovers and the server restarts.

History projects action names, sequence, timestamps, status and safe codes. Arguments and results exist in memory for the original request. A screenshot stays on the desktop. A user who wants a new attempt must supply the input again and consider whether an earlier action already happened. Cancellation and automatic resumption are outside the current API.

## Database recovery

Migration 23 adds credential lifecycle columns and redacts legacy command audit fields while retaining rows, timestamps and safe outcomes. Verified backups use SQLite's online backup API. Restore accepts schema 22 or 23, publishes to a new path and revokes restored user and device credentials before startup reconciliation. The separate v2.2 rollback route preserves schema 22 and replaces device token digests. Configure a fresh JWT key before starting v2.2 with that database.
