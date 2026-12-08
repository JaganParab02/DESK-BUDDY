# DeskBuddy — Codex master implementation brief

**Target:** v2.2 — durable workflows and safe recovery  
**Repository:** `JaganParab02/DESK-BUDDY`  
**Planning baseline:** v2.1 documentation on GitHub `main`, checked December 8, 2026.  
**Authority:** the actual local repository, existing user changes and passing tests take precedence over assumptions in this brief.

## 1. Prompt for Codex

You are the implementation engineer for DeskBuddy, an AI-powered assistant for a user's own registered computer. Work in the currently opened VS Code repository. Implement v2.2 end-to-end, not just a proposal. Read this entire brief before editing. Inspect the repository first, report discrepancies, preserve existing work, and use the established architecture and naming conventions. Make focused, testable changes. Do not implement later releases yet.

The goal is to make existing AI workflows durable, observable and recoverable without creating duplicate desktop actions, weakening device ownership checks, or bypassing visible local approval. Treat all LLM output and remote responses as untrusted input. Do not add remote shell execution, unattended desktop control, arbitrary executable paths, remote screenshot transmission, or additional remote-control actions.

## 2. Start with repository inspection

Run the following from the repository root (PowerShell or a compatible terminal):

```powershell
git status --short --branch
git remote -v
git branch --show-current
git log -5 --oneline
git fetch origin
git diff --stat
git diff --cached --stat
```

Read `README.md`, `CORE_UPGRADE.md`, any existing `AGENTS.md`, the backend models and database setup, authentication/ownership dependencies, command routes/service, workflow service, WebSocket manager, schemas, inference service, desktop protocol, tests and CI configuration. Inspect actual files rather than assuming the README is perfectly current.

- Do not reset, stash, overwrite, delete or commit unrelated local work. Do not switch branches if doing so would endanger local changes. If blocked, report the conflict rather than silently discarding changes.
- If already on the appropriate feature branch, reuse it. Otherwise create a branch from the current verified baseline if safe:

```powershell
git switch -c feature/v2.2-durable-workflows
```

If it already exists, inspect it before switching. Do not force-pull, force-push or change repository permissions. GitHub's chat integration previously returned HTTP 403 when creating a documentation branch; local authenticated Git may behave differently. No remote push or pull request is authorized by this brief.

### Baseline tests

Use the existing configured virtual environment if available. If dependencies are missing, follow the repository README; install only declared development dependencies into the project environment. For a fresh local Windows environment, if appropriate:

```powershell
python -m venv venv
.\venv\Scripts\python.exe -m pip install -r backend/requirements.txt
.\venv\Scripts\python.exe -m pip install -r backend/requirements-dev.txt
.\venv\Scripts\python.exe -m compileall -q backend desktop_agent
Push-Location backend
..\venv\Scripts\python.exe -m pytest -q --timeout=30 tests
Pop-Location
```

If using an already activated environment, replace the executable with `python`. On POSIX use the corresponding environment executable (e.g. `venv/bin/python`). Adapt paths and commands to the actual repository. Record the baseline test results; do not claim that the earlier reported 30 passed/1 skipped still applies unless reproduced. Never use a live personal database or real desktop actions in automated tests. Do not print credentials, `.env` contents, tokens, private prompts, or local filenames in the report.

## 3. Known architecture (verify before changing)

- Python/FastAPI backend, SQLite and SQLAlchemy, single-process in-memory WebSocket session manager.
- User JWT authentication and device ownership, hashed device credentials, device bearer authentication.
- REST `POST /command` and `POST /command/natural`; agent WebSocket `/ws/agent/{device_id}`.
- AI plans consist of one to five strictly validated sequential actions. Providers documented: Ollama, Groq, OpenAI and Gemini. Local-to-cloud fallback is opt-in.
- Agent independently validates action, arguments and expiration, requires visible local approval for every action, and returns correlated responses. No automatic replay of side effects.
- Existing action allowlist: `open_app`, `get_system_status`, `search_file`, `take_screenshot` (local save/path only). No expansion in v2.2.
- Existing heartbeat, session-bound request correlation, bounded pending requests, redacted audit logging and timeout/disconnect handling.
- TLS required for non-loopback agent connections. Single worker only until a future distributed connection architecture is designed.

## 4. v2.2 implementation scope

### A. Durable data model and migrations

Implement persistent workflow and step records using existing SQLAlchemy conventions. Choose names consistent with the codebase. Suggested minimum fields:

| Entity | Required information |
|---|---|
| Workflow | ID, owner user ID, device ID, status, creation/update timestamps, optional started/finished timestamps, continue-on-error policy, safe error code |
| Step | ID, workflow ID, sequence, allowlisted action, status, attempt/request identifier, timestamps, safe error code |
| Idempotency | Owner, operation/endpoint scope, key digest or validated key, canonical request fingerprint, workflow ID, timestamp/retention metadata |

Enforce foreign keys, unique step position per workflow, unique scoped idempotency keys, appropriate indexes and transactional state changes. Use UTC timestamps. Store no raw credentials, free-form prompts, full desktop responses, screenshots or unnecessary personal data. Do not persist raw action arguments that may contain filenames or private data by default. Persist only safe action metadata and enough information to track progress; if a future action requires sensitive arguments, ask the user to resubmit them rather than silently storing them. Keep history bounded/paginated and document retention.

Use a versioned, repeatable migration compatible with existing databases and the current token migration. Reuse an existing migration mechanism, if present; otherwise use a minimal explicit versioned migration with tests. Avoid dropping or destructively recreating tables. Test on a temporary copy and document backup/rollback requirements. Do not touch the user's real database during tests.

### B. Explicit workflow and step lifecycle

Use a documented finite-state machine (names can adapt to existing enums):

```text
queued -> running -> succeeded / failed / denied / outcome_unknown
queued -> cancelled (only if safely cancellable before dispatch)
running -> interrupted (only when no action is in flight and continuation is unsafe)
```

Define step states such as `pending`, `dispatching`, `running`, `succeeded`, `failed`, `denied`, `outcome_unknown`, `skipped`, `cancelled` as appropriate. Define allowed transitions centrally, with invariants and tests. An ordinary error may continue only according to existing `continue_on_error` policy; denial, timeout, uncertain outcome and disconnect must stop remaining steps. Define partial-success semantics and never label a workflow fully successful when a step failed. Terminal states must not be silently overwritten. Duplicate/stale responses must not advance the state machine twice.

Persist the workflow and validated step metadata **before** dispatch. Persist a dispatch marker/request identifier in a committed transaction **before** sending the command; finalize from the authenticated session-correlated response. Treat a crash between marking dispatch and recording the outcome as uncertain even if delivery cannot be established. Do not claim exactly-once execution: a remote side effect and a database transaction cannot be made atomic by this design.

### C. Idempotent request submission

Add support for an optional `Idempotency-Key` header to existing command submission endpoints, preserving backwards compatibility for clients that omit it. Validate and bound the key. Scope it to authenticated owner and operation, include the target device and normalized client input/policy in the fingerprint, and avoid storing raw prompt text. Use a keyed fingerprint where appropriate to reduce guessability of sensitive input; do not reuse secrets carelessly or log the fingerprint input.

- Same owner, key and request: return existing workflow identity/status without planning or dispatching again.
- Same owner/key/scope but different request: return a documented conflict (e.g. HTTP 409).
- Different owners: independent scopes; never leak another user's workflow.
- Concurrent duplicate requests: enforce uniqueness in the database and handle integrity errors safely; do not rely only on a Python dictionary or check-then-insert.
- Define how a reservation is finalized or recovered if planning fails or the server crashes before plan persistence; do not allow a second dispatch through this window. Choose a bounded documented retention window; do not silently promise deduplication forever.
- Make an explicit distinction between an idempotent submission and an action that is safe to replay. This feature does not authorize automatic replay of remote actions.

### D. Workflow management API

Propose and implement authenticated read endpoints using project naming conventions, e.g.:

```text
GET /workflows?limit=20&offset=0&status=...
GET /workflows/{workflow_id}
```

Return minimal workflow and step history, timestamps and safe status/error codes. Bound pagination and validate filters. Enforce ownership on every lookup, including device filters; do not expose other users' records or distinguish inaccessible objects unnecessarily. Preserve existing `/command` and `/command/natural` response contracts as far as possible; document any necessary additive workflow ID/status fields and status-code changes.

If cancellation is straightforward, provide a queued-only cancellation operation with atomic conflict handling; otherwise leave cancellation out and document it as pending. Do not imply that a dispatched action can be undone or stopped remotely. Do not introduce a generic resume/retry endpoint that replays uncertain steps.

### E. Safe recovery and reliability

On startup, reconcile incomplete workflow records before accepting execution. For workflows with an in-flight/dispatching step and no durable terminal result, mark the step and workflow `outcome_unknown`; leave later steps skipped or otherwise explicitly unexecuted. If an incomplete workflow has no in-flight step, mark it interrupted or cancelled according to a documented policy. Do not resume interrupted workflows automatically, even if the agent reconnects. Completed steps must never be rerun by reconciliation. Repeated startups should be harmless.

Continue using session-bound correlation, request deadlines, device ownership checks, bounded pending requests and local user approval. Make errors between DB writes, dispatch and response processing safe and observable. A failed final DB write after a successful remote action is still an uncertain durable outcome. If adding timeouts or retries, limit retries to safe infrastructure work (e.g. a pre-dispatch transient database operation) and never retry an ambiguous desktop action. Keep blocking operations off the async event loop and keep SQLAlchemy sessions scoped appropriately. Avoid holding a DB transaction open across model calls or WebSocket I/O.

### F. Privacy, resource limits and logging

Use structured, redacted workflow ID/step ID/status logging. Avoid logging passwords, bearer tokens, prompts, private arguments, raw agent results or screenshots. Maintain existing bounded concurrency and inference limits. Do not claim per-user throttling, production readiness or horizontal scaling unless separately implemented and validated; those belong to later releases. Do not add new dependencies unnecessarily.

## 5. Required tests and acceptance criteria

Add focused unit tests and simulated API integration tests, reusing existing fixtures and fake sockets. At minimum cover:

- Existing auth, device ownership, command validation and mandatory local approval behavior remain intact.
- Valid single-action and multi-step workflow persistence, ordering and terminal states.
- Planning/validation errors create no executable invalid plan; no invalid action is dispatched.
- Ordinary step failure with both continue-on-error settings, denial, timeout and disconnect; later actions are not sent when outcome is uncertain.
- Duplicate and concurrent idempotency submissions dispatch at most once; changed payload conflicts; users are isolated.
- Crash/restart simulation before dispatch marker, after marker before sending, after sending before recording result, and after a terminal result; no automatic replay and repeatable reconciliation.
- Stale/duplicate response and wrong-session response are rejected by existing security controls.
- History list/detail ownership, pagination bounds and safe response payloads.
- Migration on fresh and representative legacy temporary SQLite databases; second startup is safe.
- No raw credentials, prompts, private file paths or full agent results in new persistent history or logs.
- Existing regression tests pass; any skipped test is reported with its reason.

Use mock inference and simulated sockets rather than actual remote execution in the automated suite. Run final checks:

```powershell
python -m compileall -q backend desktop_agent
Push-Location backend
python -m pytest -q --timeout=30 tests
Pop-Location
git diff --check
git status --short
git diff --stat
```

Use the actual virtual environment executable and existing repository lint/type-check commands if configured. Inspect the complete diff for secrets, unrelated changes and security regressions. Report any live Windows or provider verification as pending unless it was genuinely performed with explicit local consent.

## 6. Maintain shared project documents

Create or update these files at the root, preserving existing user-authored contents and merging rather than replacing any existing instructions:

| File | Content |
|---|---|
| `AGENTS.md` | Concise standing instructions: inspect baseline, preserve changes, maintain local consent, keep allowlist, never replay uncertain actions, redact secrets, run tests, update docs, no unauthorized push. Link other documents. |
| `ROADMAP.md` | Version plan in section 7; mark proposed features explicitly. Include dependencies and exit criteria. |
| `ARCHITECTURE.md` | Verified module map, trust boundaries, REST/WS flow, DB model, workflow state machine, idempotency and recovery design. Include Mermaid diagrams if useful. Distinguish current from future architecture. |
| `PROGRESS.md` | Actual branch/baseline, completed/partial/pending items, commands and exact test results, blockers and unverified items. No invented progress or test counts. |
| `CHANGELOG.md` | Summarize v2.1 from verified source and record v2.2 changes under Unreleased until validated. |
| `README.md` / `CORE_UPGRADE.md` | Update endpoint examples, migration/recovery behavior, privacy limitations, setup and testing notes as needed; retain accurate existing content. |

This master brief can remain as a reference, but `AGENTS.md` should contain durable project rules and `PROGRESS.md` should reflect the latest actual state so subsequent Codex sessions can continue from them.

## 7. Proposed roadmap (do not build beyond v2.2 now)

| Release | Priorities | Exit criteria |
|---|---|---|
| v2.1 — secure execution | Existing AI planner, validation, authentication, session correlation, visible local consent | Core exists in GitHub documentation; rerun local regression tests and verify local checkout. Real Windows/provider testing remains separate. |
| v2.2 — reliable workflow engine | Durable history, idempotency, explicit state transitions, safe restart recovery, read API | Migration and regression tests pass; no duplicate dispatch on tested retry/crash cases; recovery never replays uncertain actions. |
| v2.3 — production hardening | Per-user/device/API rate limits, token/device revocation and rotation, request limits, TLS deployment, Docker, health/readiness, backup/restore and observability | Controlled deployment tests and security review; no public exposure before hardening. |
| v2.4 — scalable backend | Evaluate PostgreSQL, distributed queue/worker and WebSocket routing, leases/fencing, bounded execution and multi-instance tests | Explicit routing/ownership design, tested coordination and safe failure recovery; do not merely increase Uvicorn workers. |
| v3.0 — intelligent assistant | Opt-in conversational memory with deletion/retention controls, context-aware planning, typed tool selection and consent-aware scheduling | Privacy controls, evaluation and tool safety tests; schedules may notify or request approval, not bypass it. |
| v4.0 — user experience | Web dashboard, device management, task progress, notifications, voice interface, mobile app | Accessible authenticated UI, clear approvals/status, platform testing and user acceptance. |

Version labels and grouping beyond v2.1 are proposed, not previously released or guaranteed commitments. Review priorities with Jagan before each new release.

## 8. Completion report and stop point

After implementation, produce a concise but concrete report in this format:

```text
DESKBUDDY v2.2 — IMPLEMENTATION REPORT
Branch / base revision:
Baseline test results:
Implementation status: complete / partial / blocked
Files added and modified:
Database migration and rollback notes:
New/updated API endpoints:
State machine and idempotency behavior:
Crash recovery behavior:
Security/privacy decisions:
Final tests: passed / failed / skipped (actual counts and commands)
Manual verification still required:
Known limitations / blockers:
Suggested next task:
Git status:
```

State what was actually done, not what was intended. If blocked, preserve working changes and provide the exact non-sensitive error and recommended resolution. Do not hide failed tests or remove security checks to make tests pass. Do not mark v2.2 complete if acceptance criteria are unmet. Do not commit, push, merge, deploy, start a persistent service or perform live desktop actions without separate user authorization. Stop after the v2.2 report and wait for review; do not automatically begin v2.3.

## 9. Optional manual Git commands for Jagan (after review only)

These are reference commands, **not instructions for Codex to execute automatically**. Stage only reviewed paths, avoiding secrets, databases and unrelated files.

```powershell
git status --short
git diff
git diff --check
# Stage individually reviewed paths, then inspect the staged diff.
git diff --cached
git commit -m "feat: add durable workflow tracking and safe recovery"
git push -u origin feature/v2.2-durable-workflows
```

If the remote push fails with HTTP 403, verify repository access and the local Git authentication method through normal GitHub controls. Do not bypass access controls. A failed push does not mean local work is lost.
