# DeskBuddy implementation record

## DeskBuddy v4.3 live updates and notifications — December 2026

### Main-branch dependency audit

The [first v4.3 push](https://github.com/JaganParab02/DESK-BUDDY/actions/runs/51796048412) passed the backend dependency audit. The desktop audit failed on Pillow 13.0.0 (CVE-2026-137940), a transitive dependency of PyAutoGUI. Running the same audit against the original desktop requirements reproduced the advisory with no fixed version listed.

The agent used PyAutoGUI only for screenshots. MSS now captures the primary monitor and encodes the local PNG. The existing permission prompt, action allowlist and response format are unchanged. Two new tests exercise PNG output from synthetic pixels and the display-unavailable error. CI runs both after the original dependency audits. Existing installations can rebuild their dedicated agent environment from the updated requirements to remove the old transitive packages.

After the repair, the full backend and desktop requirement audits each reported zero known vulnerabilities. Both Python trees compiled. The combined SQLite and PostgreSQL suite passed all 92 tests in 104.03 seconds with a 30-second per-test timeout. Both 32-request benchmarks completed with zero errors, and both synthetic screenshot tests passed. Live screen capture remains a separate operator check.

### Implementation and local review

Started from clean v4.2 commit `b82466fd7be733c40f3f92b10d6fdd0134254ca7` on `feature/v4.0-complete-ecosystem`. An initial baseline run hit the 30-second test timeout. A fresh copy of that commit passed all 88 backend tests in 124.25 seconds with real PostgreSQL and both benchmark configurations enabled.

The workspace now refreshes workflow state and steps, device presence, schedules, reminders and unread counts every 20 seconds while visible and online. The center retains 30 days of account activity, supports individual and bulk read updates, links to the relevant device, schedule or workflow and lets users mute future events by category. Users can enable browser alerts for the current signed-in tab. The server writes events and resource transitions atomically. A deterministic primary key suppresses duplicates across participating processes.

| Change | Files or interface |
|---|---|
| Persistence and delivery | New `backend/notification_store.py` and `backend/notifications.py`. Producers in `workflow_store.py`, `pg_queue.py`, `pg_sessions.py`, `command_service.py`, `device_routes.py`, `assistant_schedule.py` and `main.py`. |
| Authenticated HTTP API | `GET /notifications`, `PUT /notifications/preferences`, `POST /notifications/read-all`, `POST /notifications/{identity}/read`. |
| Migration and recovery | `assistant_models.py` adds migration 43 after 30. `db_backup.py` accepts validated v30 and v43 histories. Core schemas remain SQLite 23 and PostgreSQL 24. |
| Frontend | New `web/src/workspace/Notifications.tsx`. Updated the shell, dashboard, operations, schedules, shared data hook and generated API types. Dependency manifests and lockfiles match v4.2. |
| Verification and review | Updated assistant, PostgreSQL, recovery and browser tests. Added a [notification center screenshot](docs/v4.3/notifications.png) and [local review steps](docs/WEB_SETUP.md#review-v43-live-updates). |

An intermediate run recorded failures in PostgreSQL idempotency/lease handling and cross-process routing/revocation. Both passed together on December 25 in 28.78 seconds using the original 30-second per-test timeout. The previous failure trace was unavailable, so the cause of that run is unconfirmed.

| Final local verification, December 25 | Result |
|---|---|
| Combined SQLite and PostgreSQL backend suite | 92 passed in 102.15 seconds, zero failures or skips. Includes migration, backup/restore, cross-replica delivery, lease expiry, owner isolation, deduplication and retention. |
| PostgreSQL benchmarks | One replica per role completed 32 requests at 8.26 requests/s. Two replicas per role completed 32 at 9.35 requests/s. Both recorded zero errors. |
| Frontend | 19 unit tests and 5 Playwright journeys passed, zero failures or skips. The Edge run took 27.6 seconds. |
| Build and tooling | Both Python trees and web test helpers compiled. Python dependency consistency, TypeScript, lint, Prettier and production build passed. OpenAPI regeneration reproduced the generated types. npm audit reported zero vulnerabilities. |
| Review | Reviewed the diff and new files, checked whitespace and inspected the screenshot. The disposable PostgreSQL cluster was stopped. The changes are local and await release approval. |

The browser suite used headless Edge, a disposable backend, a simulated agent and a mocked browser permission/notification API. It observed an account event created while the browser was offline and verified that reconnect updated both the unread count and the browser alert. Operating-system notification rendering, production migration and live-device checks remain pending. v4.4 covers the mobile companion and requires a separate approval.

## DeskBuddy v4.2 complete web application — 2026-12-17

The clean feature branch started at `9abdbfdc83d23ef1ce9254fc3e36bf685154cd79`, the published v4.1 commit. Its four GitHub Actions jobs passed. The local v4.1 baseline passed 86 backend tests in 82.09 seconds, 15 client tests and four browser tests. [Baseline CI](https://github.com/JaganParab02/DESK-BUDDY/actions/runs/49865027251)

| Area | Implemented locally |
|---|---|
| Dashboard and chat | Owner-scoped snapshots, independent session-only threads, search, titles, rename/delete, copy, bounded follow-ups and per-turn disclosure controls. |
| Devices and workflows | Enrollment, credential rotation/revocation, four validated action forms, explicit plan review, workflow references, device and status filters, ordered steps, pagination and cancellation when supported. |
| Memory and settings | Policy, retention, creation, review, search, editing, removal, export, appearance, account preferences and provider configuration status. |
| Schedules | Agenda, recurrence, timezone, edit/pause/resume/delete, inbox, occurrence history and explicit submission of due desktop proposals. |

The authenticated `GET /assistant/status` exposes the provider name and configuration flag. `GET /assistant/schedules/inbox` returns paginated owner-scoped occurrences. Workflow reads add `phase`, `can_cancel` and an optional planning filter. The PostgreSQL test observes a real lease through queueing, planning and recorded plan commitment. All persistence uses existing database revisions. Dependency and lockfiles required no changes.

| Final local verification | Result |
|---|---|
| Python compilation and regression | Both Python trees and the web test helpers compiled. The combined SQLite/PostgreSQL suite passed all 88 tests in 118.08 seconds, including assistant evaluations. Zero failures or skips. |
| PostgreSQL benchmarks | Each configuration completed 32 requests with zero errors. Both one- and two-replica configurations ran on the disposable cluster. |
| Client and browser tests | 19 Vitest tests and five Playwright journeys passed, zero failures or skips. The final Edge run took 22.5 seconds against a disposable backend with mocked inference and a simulated WebSocket agent. |
| Contract and build | OpenAPI regeneration reproduced the checked working-tree schema. Strict TypeScript, lint, formatting and production build passed. Rollup reported the two existing React Router client-directive warnings. |
| Dependency and diff review | npm audit reported zero vulnerabilities. Python dependency consistency and Git whitespace checks passed. New text files were also checked for trailing whitespace. |

Two test failures were resolved during verification. The inbox and history serializers represented the same UTC instant using different ISO suffixes. The regression now compares parsed timestamps while checking the other fields exactly. The browser test timed out matching the action selector by label text. Its accessibility snapshot identified the control as a combobox named Action, and the test now selects that role and name. Fault injection verified one attempted submission across a network failure. Rotation disconnected the simulated agent and revocation updated the device list.

The run used `python -m compileall -q backend desktop_agent web/scripts web/tests` and, from `backend/`, `python -m pytest -q --timeout=30 --tb=short --show-capture=no tests` with dotenv disabled, a disposable PostgreSQL URL and `DESKBUDDY_BENCHMARK=1`. The browser review guide includes the frontend verification commands, mock-provider startup and four screenshots. [Reproduce the web review](docs/WEB_SETUP.md)

**Release checkpoint.** Implemented and tested locally on `feature/v4.0-complete-ecosystem`. Commit, push, hosted CI and v4.3 await owner authorization. Browser coverage used headless Chromium and a mobile-width viewport. A live provider, a physical Windows agent, production deployment and native devices remain separate operational checks.

## DeskBuddy v4.1 frontend foundation — 2026-12-16

The clean v4 feature branch started at `14b192127a1c6dc2c42622c9de36e6f2977e66fb`, matching local and remote main. The v3.0 baseline passed 85 tests in 102.88 seconds with both PostgreSQL benchmarks enabled. [Baseline GitHub Actions run](https://github.com/JaganParab02/DESK-BUDDY/actions/runs/49554376608)

The browser workspace implements policy-aware registration, sign-in, session expiry, account-wide sign-out, protected routing and a home screen with live backend readiness. Other navigation destinations identify their planned milestones. React, React Router and Lucide are runtime dependencies. Vite, TypeScript, ESLint, Prettier, Vitest, Playwright, axe and openapi-typescript provide the toolchain. The generated contract and npm lockfile are included. [Architecture](ARCHITECTURE.md) · [Startup, test commands and screenshots](docs/WEB_SETUP.md)

Two read endpoints expose the configured registration policy and the current user's username. Database revisions remain SQLite 23, PostgreSQL 24 and assistant 30. The client keeps bearer tokens in memory and aborts requests from an earlier session. The first live browser run exposed an invalid receiver for the browser fetch function. Wrapping the call fixed sign-in and policy discovery. The integration tests exercise real account creation, revocation and account switching against a disposable backend.

| Local verification | Result |
|---|---|
| Python compilation and full backend regression | Both Python trees compiled. The initial 86 tests passed in 93.24 seconds. The final pre-push run passed all 86 in 97.28 seconds with SQLite, PostgreSQL 17.4, assistant evaluations and both benchmarks. Zero failures or skips. Both final 32-request benchmark cases reported zero errors. |
| Clean dependency installation | `npm ci --no-fund` installed 179 packages and audited 180 with zero reported vulnerabilities. |
| Contract and static checks | Regeneration produced the same schema hash. Formatting, lint and strict type checking passed. |
| Client and browser tests | 15 Vitest cases and 4 Playwright tests passed, zero failures or skips. Headless Edge verified deadline expiry, closed registration, live authentication, invalid credentials, account clearing, keyboard dialogs, mobile layout, backend errors and server revocation. Selected WCAG checks passed on dark and light authentication and home screens. |
| Production build | Vite generated the static bundle. Rollup reported two ignored React Router client directives. |

Python verification used `python -m compileall -q backend desktop_agent` and, from `backend/`, `python -m pytest -q --timeout=30 --tb=short --show-capture=no tests` with dotenv disabled, `DATABASE_URL=sqlite://`, a disposable PostgreSQL URL and `DESKBUDDY_BENCHMARK=1`. Browser verification used synthetic accounts and captured the actual local screens. Human interaction with a deployed site, live desktop/provider behavior and production migration rehearsals remain operational checks.

**Release checkpoint at pre-push review.** Implemented and tested locally. The owner authorized the feature-branch push. The commit, remote ref and hosted CI result are verifiable through [feature-branch Actions](https://github.com/JaganParab02/DESK-BUDDY/actions?query=branch%3Afeature%2Fv4.0-complete-ecosystem). Merge, deployment and v4.2 remain pending separate approval.

## DeskBuddy v3.0 local release review — 2026-12-15

Branch `feature/v3.0-intelligent-assistant` started from a clean checkout of remotely verified `049f45cc875980c780662586e7e5d327aa3b15c9`. Both the original run and release verification used Python 3.11.9, disposable SQLite databases, a loopback PostgreSQL 17.4 cluster, simulated agents and mocked inference.

| Milestone | Implemented behavior |
|---|---|
| 3.0.1 Conversation | Independent signed continuations, bounded caller-supplied recent messages, intent and action summaries, device clarification, one structured provider request per turn and signed status follow-ups. |
| 3.0.2 Memory | Owner-scoped policies, reviewed proposals, explicit episodic workflow summaries, bounded retrieval, edit, deletion, export and expiry. Keyword retrieval is available on both databases. An operator-supplied word-vector vocabulary enables offline semantic similarity. |
| 3.0.3 Planning and tools | Nineteen typed tools across four categories. Read-only utility selection validates model arguments. Reviewed one-to-five-step desktop plans use the durable workflow engine and require an idempotency key. |
| 3.0.4 Scheduling | Bounded interval and calendar recurrence, timezone conversion, durable deduplication and due-time authorization. History records reminders, workflow counts, desktop proposals and linked workflow outcomes. PostgreSQL workers coordinate ticks; the SQLite process runs a local clock. |
| 3.0.5 Personalization | Local preference recall and approved app selection. Explicit preferred-device requests resolve within the caller's active enrollments. Per-turn consent controls disclosure of retrieved notes and response preferences to the configured provider. |
| 3.0.6 Release verification | Assistant migration 30 is additive alongside the existing core ledger. Backup inspection, SQLite transfer and PostgreSQL restore cover assistant data. Restore disables retrieval and pauses active schedules. The README documents the authenticated client contract. |

### Evaluation record

Final combined run on the reviewed working tree: **85 passed, zero failures or skips in 82.74 seconds**, with the 30-second per-test timeout. Both 32-request simulated benchmarks reported zero errors. Both Python trees compiled, dependency consistency and Git whitespace checks passed, and OpenAPI generation verified authentication on all 17 assistant paths. The feature branch is uncommitted. Hosted v3.0 CI and live provider/device testing have not run.

The unchanged v2.4 combined baseline passed **75 tests in 83.12 seconds**. The final suite adds nine assistant API evaluations and a PostgreSQL contention/restart/revocation test. The latter runs two scheduler ticks concurrently and checks a subsequent restart tick against the same occurrence. The backup/import drill also checks transfer of the opt-in policy and its reset on restore.

The assistant evaluations cover pending versus approved memory, cross-account access, local vector relevance, deletion and expiry, provider-sharing consent, conversation isolation, device clarification, preference recall, malformed model proposals, multi-step review, utility selection and validation, terminal denial, bounded result follow-ups, month-end/DST behavior, and a consumed scheduled proposal after an offline submission. Run from `backend/` using `python -m pytest -q --timeout=30 tests` with `DESKBUDDY_TEST_POSTGRES_URL` pointing at a disposable database and `DESKBUDDY_BENCHMARK=1`. CI runs the PostgreSQL module independently as well. Intermediate testing caught an assertion that compared a normalized app preference with a differently cased spelling. Two benchmark replicas failed startup in an intermediate working tree; subsequent combined runs completed both benchmark configurations.

### Security and operational limits

Reviewed the model-output boundary, tool selection, memory owner scoping, consent before provider disclosure, schema privileges, admission to desktop dispatch, stale credentials and one-shot schedule submission. Signed context tokens are readable by their holder and expire. Client-selected messages are sent to the configured provider. Client transcripts, provider copies and exports require their own lifecycle controls. Schedule specifications contain the inputs the user chose to schedule; restrict database and backup access. Memory label checks can reject recognizable credential forms, but cannot identify every possible secret in a user-authored label.

The reminder interface is a polled inbox. A crash after reserving an occurrence may prevent delivery; the associated history can show a reservation without a workflow. The deterministic evaluation measures the tested contracts. Live model quality, production upgrade/restore, a real Windows approval rehearsal and v4.0 client UX remain external verification items.

## v2.4 CI repair - 2026-12-14

Inspected the clean `main` checkout at `d929580d5af6cfd1f905a270686c179ea69ae4ba`; its upstream is `origin/main`, and a read-only remote check confirmed the same commit. Reviewed SQLite migration 23 and PostgreSQL migration 24 before editing. Private configuration and databases were excluded from the verification checkout.

### Actual Actions failure

Retrieved the workflow at the failing commit, run metadata, job steps and logs for all three jobs in [DeskBuddy core tests run 48131837533, attempt 1](https://github.com/JaganParab02/DESK-BUDDY/actions/runs/48131837533), the only run returned for this commit. The run started on 2026-12-08 at 18:34:33 UTC.

- [PostgreSQL job 147709773879](https://github.com/JaganParab02/DESK-BUDDY/actions/runs/48131837533/job/147709773879) installed dependencies and started its database successfully, then reported **8 setup errors and 2 opt-in benchmark skips**.
- Each error followed `postgres` fixture -> `device_routes` -> `dependencies` -> `auth.SECRET_KEY = jwt_secret()`. The fixture assigned its ephemeral `JWT_SECRET_KEY` only after those imports. With no private `.env` or inherited key, the existing secret validation correctly raised `RuntimeError` before any PostgreSQL test body ran.
- The core job passed **64 tests, with 10 PostgreSQL/benchmark skips**. Both dependency audits passed. There was no evidence of a migration, dependency-installation or PostgreSQL-service failure.

### Targeted fix and regression

Moved the fixture's existing random test-key assignment before application imports. Added a fresh-interpreter regression that blocks dotenv loading, clears inherited JWT/queue keys, uses an in-memory SQLite bootstrap engine, confirms missing-key validation still rejects startup, and then creates and tears down the real disposable PostgreSQL fixture. It verifies authentication captured the fixture key. This prevents earlier API imports or private configuration from masking the setup-order defect. The regression failed with the original import-order traceback before the fix and passed afterward.

Only PostgreSQL test setup and regression coverage changed. Runtime authentication, ownership checks, the action allowlist, approval, session fencing, expiry, no-replay behavior, migrations and CI checks are unchanged. Architecture and roadmap behavior did not change; v3.0 work has not begun.

### Verification

Used Python 3.11.9 on Windows and a separate loopback-only PostgreSQL 17.4 cluster with matching native backup utilities. The original virtual environment referenced a missing Python installation, so declared development requirements were installed into a separate workspace environment. Tests ran in a tracked-files-only copy with a sanitized process environment, disposable databases, simulated agents and mocked inference. No private `.env`, database or live desktop was used.

| Check | Actual result |
|---|---|
| Unmodified SQLite baseline, `python -m pytest -q --timeout=30 tests` | 64 passed, 10 PostgreSQL/benchmark skips in 21.05s. |
| Unmodified PostgreSQL baseline, `python -m pytest -q --timeout=30 tests/test_postgres.py` | Reproduced the CI failure: 8 setup errors, 2 benchmark skips in 1.97s. |
| New regression before the fix | 1 failed with the same missing-key import traceback; 10 deselected. |
| Fixed SQLite suite, `python -m pytest -q --timeout=30 tests` | 64 passed, 11 PostgreSQL/benchmark skips in 21.74s. |
| Fixed PostgreSQL suite, benchmarks enabled, `python -m pytest -q --timeout=30 tests/test_postgres.py` | 11 passed, no skips in 72.57s. Includes native backup/restore and both 40-request benchmarks, each with zero request errors. |
| Combined full suite with PostgreSQL and benchmarks enabled, `python -m pytest -q --timeout=30 tests` | 75 passed, no failures or skips in 84.24s. |
| Compilation and dependency consistency | `python -m compileall -q backend desktop_agent` and `python -m pip check` passed. |
| Final review | Inspected the complete Git diff; `git diff --check` passed. All 59 tracked Python files match the tested copy. Only the PostgreSQL test file, this progress record and the changelog changed. |

PostgreSQL runs set `DESKBUDDY_TEST_POSTGRES_URL` to the disposable cluster; benchmark runs also set `DESKBUDDY_BENCHMARK=1` and `DESKBUDDY_BENCHMARK_REQUESTS=40`. The per-test timeout remained 30 seconds. All per-test databases were removed and the disposable cluster was stopped after verification. Local verification uses Windows/PostgreSQL 17.4 rather than the hosted Ubuntu/PostgreSQL 17 Alpine environment. No new hosted run was triggered, and no commit, push or deployment was performed.

## v2.4 scalable backend

Status is **complete for local review**. Branch `feature/v2.4-scalable-backend` starts at fetched `origin/main` commit `94804f91c23c1dcf67230d4636eee7b25635ba2a`. The original checkout was clean and the pre-edit test suite passed all 64 tests. Work is presented before commit or deployment.

### Architecture and security review

| Initial limitation | Implemented behavior |
|---|---|
| SQLite writer serialization, SQLite-only insert and startup migrations | SQLite remains local. PostgreSQL uses bounded pools, dialect-aware persistence, controlled schema 24 migration under an advisory lock and startup schema validation. |
| The HTTP handler owned inference and the whole desktop workflow | Atomic reservation and encrypted durable queue. Independent worker processes claim with increasing fences, renew leases and serialize work per device. |
| Local pending futures and WebSocket presence made routing dependent on process placement | A gateway keeps only its own sockets. PostgreSQL coordinates session generation and a durable one-shot handoff. The gateway validates current device, route, job and dispatch before transmission or result acceptance. |
| Per-process auth quotas and local socket invalidation | Sharded shared quota state, shared JWT version checks and transactional device invalidation. Gateways close obsolete sessions when they observe invalidation. Database outages fail closed. |
| Recovery happened only during a single-process startup | Workers reconcile expired leases while other instances stay active. Only a job whose plan has not been persisted is eligible for requeue. Unresolved durable dispatches become unknown. |
| SQLite-only backup and recovery | PostgreSQL logical backup runbook and tested restore reset. The SQLite importer verifies schema, counts and constraints in an empty destination, transfers credential and workflow state, and advances sequences before cutover. |

Reused features include bcrypt, PyJWT, hashed device credentials, the four-action model and agent protocol, visible local approval, step sequencing, idempotency fingerprints and audit retention. Psycopg adds the PostgreSQL driver. Cryptography is declared directly for AES-GCM queue envelopes. The queue key is separate from the JWT signing key. PostgreSQL provides coordination and durability for this release. No broker is required.

Final review covered consistent device-before-job locks at the transport boundary, lease and session expiration, replay and duplicate acknowledgement, queue capacity, reaper behavior, credential restoration, and fail-closed quotas. A send that cannot be confirmed and persisted stays unknown. A lost HTTP result can be recovered as workflow metadata. Full replies live only in short-lived encrypted mailboxes for the originating synchronous caller. No exactly-once claim is made for external desktop actions.

### Verification

- Both Python trees compiled. The full suite passed 72 tests with a 30-second per-test timeout. Two opt-in benchmark cases were run separately.
- Disposable PostgreSQL 17.4 exercised concurrent migrations, cross-instance idempotency, queue backpressure, worker claim/renewal/expiration, fencing, duplicate transport handling, shared quotas, SQLite import, sequence reconciliation and native `pg_dump`/`pg_restore`.
- Two API processes, two gateway processes and two workers against real PostgreSQL handled dispatch from one API to another process's simulated socket. Revocation closed that socket, invalidated the device credential and stopped the workflow as unknown. Logout applied across instances. Deliberate loss of test database connectivity failed closed and recovered when the database became reachable again. A separate graceful worker shutdown test verified heartbeat retirement.
- The Python advisory scan reported no known vulnerabilities in the resolved backend dependencies, including Psycopg.
- Caddyfile and Compose configuration validation passed. The Docker Desktop Linux daemon was unavailable, so image build and container runtime checks remain pending. The local server, sockets and provider fixture were disposable. The owner-reported v2.3 Windows/provider rehearsals remain separate from v2.4 live verification.

### Performance rehearsal

Windows build 22631, Intel Core i5-11300H with 8 visible logical CPUs, Python 3.11, and PostgreSQL 17.4 on the same host. Each run used 40 synchronous one-step submissions, 8 request clients, 4 simulated agents, up to 4 active workflows per worker, a pool cap of 8 per process, and immediate fake acknowledgements. Startup and enrollment were outside the timing window. The single-replica baseline used one combined API/gateway process and one worker. The comparison used two of each.

| Combined API/gateway processes and workers | Seconds | Requests/sec | Completed workflows/sec | Median | P95 | P99 | Median queue wait | DB sessions after load | Errors |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| 1 + 1 | 4.078 | 9.81 | 9.81 | 773.0 ms | 1143.3 ms | 1254.5 ms | 367.5 ms | 14 | 0/40 |
| 2 + 2 | 4.125 | 9.70 | 9.70 | 672.0 ms | 1125.8 ms | 1150.1 ms | 286.5 ms | 21 | 0/40 |

The extra replicas reduced median latency and queue wait in this short run. Throughput was essentially unchanged, and the database maintained more sessions. The small sample, single host, four per-device execution lanes and simulated acknowledgements limit the conclusion. The workload does not measure real provider latency, approval time or network-separated replicas.

To reproduce from `backend/`, set `DESKBUDDY_TEST_POSTGRES_URL` to a disposable server that permits creation of test databases. Set `DESKBUDDY_BENCHMARK=1` and `DESKBUDDY_BENCHMARK_REQUESTS=40`. Run `python -m pytest -q --timeout=30 tests/test_postgres.py -k benchmark`. The run prints throughput, latency, queue wait, connection count and errors.

### File inventory

- Deployment files created are `Caddyfile.scalable`, `compose.scalable.yaml` and `postgres-init.sql`.
- Backend files created are `backend/agent_messages.py`, `backend/coordination_models.py`, `backend/pg_gateway.py`, `backend/pg_queue.py`, `backend/pg_rate.py`, `backend/pg_schema.py`, `backend/pg_sessions.py`, `backend/queue_crypto.py`, `backend/worker.py` and `backend/tests/test_postgres.py`.
- Backend files modified are `backend/.env.example`, `backend/command_routes.py`, `backend/config.py`, `backend/database.py`, `backend/device_routes.py`, `backend/logger.py`, `backend/main.py`, `backend/protection.py`, `backend/requirements.txt`, `backend/serve.py`, `backend/workflow_routes.py` and `backend/workflow_store.py`.
- Project files modified are `.github/workflows/deskbuddy-ci.yml`, `ARCHITECTURE.md`, `CHANGELOG.md`, `DEPLOYMENT.md`, `PROGRESS.md`, `README.md` and `ROADMAP.md`.

See [architecture](ARCHITECTURE.md) for diagrams and the failure model, [README](README.md) for API compatibility, and [deployment](DEPLOYMENT.md) for Windows verification, deployment, migration, backups and rollback. The Compose PostgreSQL and proxy instances remain centralized. Native Windows/device and provider rehearsals, container networking and image verification, and longer multi-host load tests remain before operational sign-off. The new ledger and worker boundaries give v3.0 a basis for further design, while live reliability and approval guarantees remain release criteria.

## v2.3 production hardening

Status is **complete for local review**. The working branch is `feature/v2.3-production-hardening`, based on fetched `origin/main` at `2bcd3e497b02c2477df728d5976d2053ac0543a5`. The initial checkout was clean. Baseline tests returned 49 passed. The owner reported successful v2.2 Windows agent, provider and migration rehearsals. Those reports are historical and separate from v2.3 verification.

### Initial and final security review

| Severity | Initial finding | Resolution or remaining exposure |
|---|---|---|
| Critical | None confirmed in DeskBuddy's enabled authentication and dispatch paths. | The single-worker deployment still requires an operational review. |
| High | Device credentials had no rotation or revocation, and a user access token could remain usable until expiration. | Owner-scoped device lifecycle endpoints fence the old socket and token. User JWTs require explicit claims and compare a server-side version. Logout revokes outstanding user tokens. |
| High | Public login, command and WebSocket admission lacked systematic quotas. HTTP bodies had no app-level ceiling or read deadline. | Added bounded IP, login-account, user and device windows, HTTP/WS admission limits and transport byte/time limits. |
| High | Dependency advisory scan flagged the old JWT stack. The v2.2 dependency floors also permitted vulnerable multipart versions. | Replaced python-jose with HS256-only PyJWT, raised FastAPI/Starlette/Uvicorn and multipart floors, upgraded container packaging tools and added CI advisory scans. |
| Medium | Local-only defaults provided no validated production security settings, trusted TLS ingress or an operational readiness check. | Added strict production configuration, explicit host/origin/proxy policy, loopback-only Uvicorn, HTTPS/WSS through Caddy and migration-aware readiness. |
| Medium | Legacy audit rows and desktop diagnostics could contain private arguments or results. Existing log messages had limited correlation. | Migration projects old rows to action and status, desktop diagnostics omit arguments and results, and JSON events use request/workflow/session identifiers. Pre-upgrade logs and backups may contain historical data. |
| Medium | Operators lacked a verified online backup path and a restore that accounted for credentials revoked after the snapshot. | SQLite online backup verifies integrity and compatibility. Restore stages a new file, invalidates credentials and leaves execution reconciliation to startup. |
| Low | Authentication failures lacked a uniform audit trail and unknown users took a distinct password-check path. | Added generic failure responses, bounded auth auditing, a dummy bcrypt check and an account-level limit shared across email and username logins. |

The final review checked authorization, SQL transaction boundaries, dispatch and response ordering during rotation, restore behavior and dependency resolution. The existing bcrypt records, device digests, ownership checks, four-action allowlist, agent-side expiry and visible approval, durable idempotency and 30-day history were reused. A revoked or stale socket cannot dispatch a later workflow step. A marker without an accepted result is treated as unknown. Recovery does not send any command.

### Verification

| Check | Result |
|---|---|
| Baseline | 49 passed before edits. |
| Python compilation and suite | Both Python trees compiled. 64 tests passed using fresh requirements in an isolated tools directory, with a 30-second timeout per test. |
| Backup and restore | Verified WAL-backed online snapshot, retention, corruption and schema rejection, overwrite protection, v2.2 to v2.3 migration, credential invalidation, schema 22 rollback and unknown-workflow reconciliation. The databases were disposable. |
| Dependency scan | pip-audit reported no known vulnerabilities in the resolved backend and desktop requirements. The original virtual environment still contains packages from the earlier release. Use a fresh environment for v2.3. |
| Proxy | Caddy 2.11.9 validated the checked-in Caddyfile. A private TLS/WSS smoke test verified the certificate, HSTS, readiness, spoofed forwarding rejection under rate limiting and active session revocation with a simulated agent. |
| Docker | `docker compose config --quiet` passed with the public example file. Image build could not connect to the Docker Desktop Linux daemon. Container runtime and image scanning remain pending. |
| Live Windows desktop and providers | Reserved for the owner-authorized v2.3 rehearsal. Automated tests used simulated sockets and mocked inference. |

### Change inventory

- Created `.dockerignore`, `Caddyfile`, `Dockerfile`, `compose.yaml` and [DEPLOYMENT.md](DEPLOYMENT.md).
- Created `backend/container_health.py`, `backend/db_backup.py`, `backend/protection.py`, `backend/provision_user.py`, `backend/serve.py`, `backend/tests/test_backup.py` and `backend/tests/test_hardening.py`.
- Updated `backend/.env.example`, `backend/ai/llm_manager.py`, `backend/auth.py`, `backend/auth_routes.py`, `backend/command_routes.py`, `backend/command_service.py`, `backend/config.py`, `backend/database.py`, `backend/dependencies.py`, `backend/device_routes.py`, `backend/inference_service.py`, `backend/logger.py`, `backend/main.py`, `backend/migrations.py`, `backend/models.py`, `backend/requirements.txt`, `backend/schemas.py`, `backend/tests/test_api_integration.py`, `backend/tests/test_recovery.py`, `backend/websocket_manager.py` and `backend/workflow_store.py`.
- Updated `desktop_agent/app_control.py`, `desktop_agent/command_handler.py`, `desktop_agent/file_search.py`, `desktop_agent/screenshot.py`, `desktop_agent/system_monitor.py` and `desktop_agent/websocket_client.py`.
- Updated `.github/workflows/deskbuddy-ci.yml`, `.gitignore`, `ARCHITECTURE.md`, `CHANGELOG.md`, `PROGRESS.md`, `README.md`, `ROADMAP.md` and `scripts/ai-assistant.sh`. Removed the unused plaintext-logging mock `backend/agent_client.py`.

Migration 23 adds `users.token_version` and `devices.revoked_at` and redacts legacy command audits. User sessions need a fresh login. New API endpoints include logout, device listing/rotation/revocation, liveness, readiness and authenticated metrics. See the [README](README.md) for the endpoint inventory and the [runbook](DEPLOYMENT.md) for production configuration, manual Windows verification and recovery or rollback.

### v2.4 readiness

The current migration ledger, credential lifecycle, recovery tests and operational counters provide a baseline for v2.4 design. Before scaling, verify production operations and define cross-worker ownership, rate limiting, lease fencing, WebSocket routing and the database migration. The current deployment uses one worker and local limiter state.

## v2.2 implementation record

Work began on `feature/v2.2-durable-workflows` at `8f60eb2`, verified against `origin/main`. The master brief was the only untracked file at the initial inspection.

### Completed

- Migration 22, durable reservations and ordered steps, guarded dispatch/result transactions, recovery and 30-day pruning.
- Optional keyed submissions on both existing routes, authenticated list/detail API, bounded pagination and session-pinned dispatch.
- Simulated integration and recovery coverage. Tests exercise same-key races, ownership, failed planning, duplicate/stale responses, malformed replies, application errors, consent, timeout, disconnect, final-write failure, restart boundaries and retention.
- Updated setup, API and rollback documentation, standing repository instructions and proposed roadmap.

### Verification

Used the project virtual environment. The API suite used a temporary SQLite database and mock inference. Recovery cases used a disposable copy of a synthetic v2.1 database. Desktop approval was simulated.

| Check | Result |
|---|---|
| Baseline Python compilation and full pytest suite | Compilation passed. 31 passed, 0 failed, 0 skipped. |
| Final Python compilation and full pytest suite | Compilation passed. 49 passed in 11.34s, 0 failed, 0 skipped. |
| Diff whitespace check | Passed. |
| Local Windows structured-command smoke test | Jagan confirmed agent approval, saved history, same-key retry, changed-payload conflict and local denial on the isolated v2.2 backend. |

Reproduction from PowerShell at the repository root:

```powershell
.\.venv\Scripts\python.exe -m compileall -q backend desktop_agent
Push-Location backend
..\.venv\Scripts\python.exe -m pytest -q --timeout=30 tests
Pop-Location
git diff --check
git status --short
git diff --stat
```

An intermediate migration fixture omitted a required legacy device name, causing seven setup errors. The corrected fixture passed all restart scenarios.

### Review still needed

Review migration and rollback on a private disposable copy before upgrading an installation. Live model-provider and deployment verification remain pending. The scope remains single-worker SQLite. A storage outage can defer final reconciliation until restart. Queued cancellation is deferred.
