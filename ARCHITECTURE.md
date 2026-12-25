# DeskBuddy architecture

## v4.3 live updates and notifications

The web client polls authenticated HTTP reads every 20 seconds while the tab is visible and online. Each resource has one active read and a retry delay capped at two minutes. Returning to the tab or going online requests a fresh snapshot. Unmounting cancels the timer and request. Desktop consent, credential handling and workflow submission stay on their existing paths.

Polling reads the same durable state from any API replica. Authenticated SSE or a separate user WebSocket would require long-lived connections, cross-replica event distribution and a reconnect protocol to recover missed events. The workspace can tolerate a polling interval and already has authenticated snapshot endpoints. The device WebSocket remains dedicated to enrolled agents.

Assistant migration 43 adds owner-scoped notifications and muted categories. Workflow closure, device lifecycle changes and due schedule occurrences write fixed-category events in the same transaction as the underlying change. A unique ID derived from owner, category, resource and transition collapses repeated inserts on both databases. Titles and descriptions come from a fixed server-side catalog. The feed orders by timestamp and ID, returns 20 items per page, and counts unread rows across all retained pages. Reads exclude entries at 30 days and the scheduler deletes expired rows. Changing preferences applies to future events.

Browser delivery requires explicit permission in a secure context and applies to the signed-in tab. The initial snapshot establishes a baseline. Subsequent snapshots can produce one native alert for newly observed unread items, with bounded ID tracking. A busy interval can produce a summary alert. The durable center holds the complete retained history. Closing the tab ends browser delivery.

## v4.2 web application

The authenticated shell hosts feature screens under `web/src/workspace/`. Conversation threads stay in the signed-in React tree across route changes and clear when that tree unmounts. Each thread holds its own device, signed continuation and short-lived result proof. The user can include up to six recent messages totaling 2,400 characters and can authorize relevant memory sharing independently for each turn. React renders provider responses as text. Device credentials appear in a one-time dialog. Browser storage holds the appearance preference.

The dashboard loads owner-scoped snapshots on entry and explicit refresh. Reviewing a plan captures its target and steps. Submission consumes the displayed proposal and supplies a fresh idempotency key to the existing backend. The UI retains a workflow reference and the signed result projection. Direct and scheduled actions use their existing authenticated submission paths. Following a timeout, the user can inspect durable history. The client does not replay the request.

Workflow history exposes the durable status plus a display phase. The PostgreSQL planning phase requires a queued natural-language workflow and a claimed job with a bound session and current lease. The cancellation endpoint independently enforces its transaction boundary. The inbox paginates due occurrences through schedules owned by the caller. Provider configuration reports an allowlisted name and configuration flag without probing the provider. Memory policy, preferences, scheduling rules and occurrence consumption use the existing v3 tables.

## v4.1 web workspace

The Vite application in `web/` uses React Router for public authentication routes and the protected workspace. The browser sends OAuth form data to the existing login endpoint and verifies the returned identity through `GET /auth/me`. The server enforces registration policy, expiry and credential revocation. The access token lives in a client instance for the lifetime of the tab. Reloading requires sign-in. A session change aborts outstanding requests, drops the token and unmounts account state. The appearance preference is the only persistent browser value.

`web/src/api/schema.ts` is generated from FastAPI's OpenAPI document. The client accepts typed operations and JSON inputs, encodes path and pagination parameters, carries correlation and idempotency headers, and bounds requests to 12 seconds. Each mutation gets one submission attempt. The home screen checks readiness and account access on entry, every 30 seconds and on user request.

Semantic CSS variables supply the dark, light and system palettes. Native inputs, disclosure menus and modal dialogs supply keyboard behavior. Component-local server state is sufficient for the two read-only home resources and avoids a persistent account cache. The development server proxies the same-origin `/api` prefix to the API role. A production static host needs SPA fallback, HTTPS and an API reverse proxy. See the [web review guide](docs/WEB_SETUP.md).

## v3.0 assistant

The authenticated assistant resources run on the API role. Conversation tokens bind an independent conversation ID, selected device, recent intent and action types, turn count and optional workflow reference to an owner and credential version. Tokens expire after 30 minutes. Clients may supply a bounded recent-message window. A separate, five-minute signed result projection can carry numeric available RAM from a confirmed status response. Database history contains action and outcome metadata.

The conversation service handles common device references and explicit memory requests locally. Other turns use one bounded provider call with a strict reply schema. Utility selections are restricted to three read-only handlers. A desktop proposal contains at most five validated steps. The review endpoint feeds those steps through the existing reservation, fencing, session correlation and local approval machinery. Independent execution authorization remains with the authenticated API and desktop agent.

Memory policy, approved and pending notes, schedules and occurrences use four relational tables in assistant schema 30. Scope and expiry are applied before ranking. The ranking uses term overlap, optional cosine similarity over local averaged word vectors, importance and update time. A maximum of eight matching notes is returned from at most 256 records per user. Vector caches contain the operator vocabulary only. The worker prunes expired rows. Disabling retrieval leaves the owner able to export or erase their data.

SQLite serializes schedule ticks with a writer transaction. PostgreSQL workers claim batches of due schedule rows using row locks and `SKIP LOCKED`. Each transaction records an occurrence and advances the schedule together. A unique schedule/time pair fences duplicates. Calendar arithmetic anchors to the original wall time, clamps month ends, selects the first repeated local time and moves a nonexistent time forward across a DST gap. Each tick coalesces overdue repetitions. A desktop occurrence is eligible for explicit submission for five minutes. Submission reserves it before crossing the workflow boundary, so a crash at that point may leave a reserved occurrence with no workflow. Inspect workflow history after interruption.

## v2.4 execution foundation

SQLite remains the single-process path for local use. PostgreSQL schema 24 supports independently replicated HTTP API processes, WebSocket gateways, and workflow workers. Each role uses the same application image. PostgreSQL owns the job queue, session leases, request quotas, credential state, and workflow history. Redis and a message broker would add another consistency boundary without replacing any of those durable writes in the current design.

## Architecture before and after

```mermaid
flowchart LR
    Client --> App["v2.3 FastAPI process"]
    App --> SQLite["SQLite history and credentials"]
    App --> Socket["Local socket and pending futures"]
    Socket <--> Agent["Windows agent and visible approval"]
```

```mermaid
flowchart LR
    Client --> Caddy
    Agent["Windows agent and visible approval"] <-->|WSS| Caddy
    Caddy --> APIs["HTTP API replicas"]
    Caddy --> Gateways["WebSocket gateway replicas"]
    APIs --> PG[("PostgreSQL")]
    Workers["Workflow worker replicas"] <--> PG
    Gateways <--> PG
```

The v2.3 HTTP request performed inference and owned dispatch till completion. Its local socket map could see only devices connected to that process. SQLite serialized writes using `BEGIN IMMEDIATE`. Starting another process would create independent quotas and presence state, allow both processes to see old credential state during dispatch, and make startup recovery unsafe against active work. PostgreSQL instances only read the version ledger at startup. A separate migrator obtains an advisory transaction lock before changing schema.

## Scheduling and fencing

1. Submission atomically reserves a workflow and writes its encrypted queue job. The existing scoped idempotency constraint is authoritative across replicas. One brief scheduling lock serializes capacity checks and per-device allocation. Workers skip locked candidates and use independent transactions for inference, plan persistence, routing, and results.
2. A worker claims the oldest eligible job, attaches its process identity and increments its fencing counter. At most one claimed workflow runs for a device. Independent devices can progress concurrently. Lease decisions use PostgreSQL's clock. Routine renewal and every worker mutation require the current owner, fence, and unexpired lease.
3. The worker pins the live session generation before planning. Each step creates a durable ledger marker and encrypted dispatch envelope together. The correct gateway advances the envelope from ready to offered, then consumes the offer in a separate transaction before its first transport attempt. Those transitions are one-way. During the bounded send it rechecks ownership, session identity and lease under the device and job locks. The worker never sends directly.
4. The gateway accepts a result only for its authenticated socket, pinned session and generation, current job and dispatch ID. Persisting a result updates the corresponding workflow step and its redacted audit atomically. Duplicate or delayed results fail the status and identity checks.
5. A worker heartbeat and bounded sweeper recover expired ownership. Work whose plan has never been persisted may be requeued while its age permits. A persisted plan without a dispatch marker is interrupted. An unresolved dispatch marker is conservatively recorded as unknown. Subsequent actions are skipped. Recovery emits no desktop commands.

The lease and database commit cannot atomically include execution on another computer. An action already delivered can complete while the worker, gateway or database is unavailable. PostgreSQL and the gateway prevent a second attempt at the same durable marker, while the agent enforces its visible approval and expiry window. The cancel endpoint applies only before the plan is persisted.

## Authentication, routing and quota state

Credential changes take the device row lock and invalidate its route generation in the same transaction as the token update. The gateway discovers invalidation on polling, closes the local socket and also checks authority before every send and response. An obsolete process cannot regain ownership after another generation has been assigned. Each instance validates the shared user token version. JWT, encryption and rate settings must be consistent across replicas.

A bounded sharded PostgreSQL quota table enforces IP, account, user, command and socket limits. Both database modes use the configurable rate window, which defaults to 60 seconds. On PostgreSQL failure security checks reject requests. Liveness stays independent. API readiness also requires a current worker heartbeat. Gateway readiness requires the database and its coordination loop.

## Privacy and operational trade-offs

No prompts, arguments or full results are added to workflow history or audit rows. PostgreSQL job envelopes use AES-GCM and a shared dedicated key. Request and dispatch payloads are cleared after use. The only full-result mailbox is for the original synchronous caller, and expires after 30 seconds if unread. The async API produces metadata only. WAL and physical storage can retain prior ciphertext, so operators protect database storage, backups and keys and exclude job data from logical backups.

Queue depth, active workers and routes, durations, and recent unknown outcomes come from PostgreSQL. HTTP counters remain per process and use process identifiers for aggregation at collection. Polling gives durable handoff without a broker. It adds database traffic and bounded latency, as does the single scheduling lock. The Caddy and PostgreSQL instances in the example Compose setup are centralized. See [deployment and recovery](DEPLOYMENT.md).

## SQLite compatibility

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
