# DeskBuddy v2.2 architecture

FastAPI runs one worker. REST users authenticate with JWTs. Device enrollment stores a token hash. Device WebSockets authenticate by bearer header. The WebSocket manager owns live connections, request deadlines, capacity limits and futures bound to a specific device and socket. A reconnect establishes a new session.

| Module | Responsibility |
|---|---|
| auth, dependencies, device_routes, command_service | Authenticate, enroll, check ownership and update presence |
| command_routes, inference_service, ai/ | Reserve submissions, validate input, plan off the event loop and pin the authorized session |
| workflow_service, workflow_store | Sequence validated actions and commit each lifecycle transition |
| migrations, database, models | SQLite schema, foreign keys and short-lived transactions |
| workflow_routes | Owner-filtered history projections |
| websocket_manager | Match terminal responses to the dispatched request and authenticated socket |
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
