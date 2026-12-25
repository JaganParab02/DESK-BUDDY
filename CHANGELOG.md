# Changelog

## v4.3 live updates and notifications — local review

- Refresh workflow steps and outcomes, device presence, schedules, reminders and unread counts when the tab is active or reconnects.
- Add a notification center with read controls, links to related resources, category preferences and opt-in browser alerts.
- Add assistant migration 43 for 30-day notification storage on SQLite and PostgreSQL. Older assistant-schema-30 SQLite backups remain eligible for upgrade.
- Replace PyAutoGUI and its Pillow dependency with MSS for approved primary-monitor captures. The agent saves the same local PNG and returns the existing response format.

## v4.2 complete web application — local review

- Add the dashboard, session-only conversation manager, reviewed plans, device setup and credential controls, workflow views, memory management, schedule agenda, reminder inbox and account preferences.
- Add authenticated provider configuration and inbox reads, workflow planning-phase filtering and cancellation availability.
- Add browser coverage with a disposable backend, synthetic provider responses and a simulated device. No new dependencies or database migrations.

## v4.1 frontend foundation

- Add a responsive web workspace with sign-in, policy-aware registration, account-wide sign-out, session expiry and backend readiness.
- Add a typed OpenAPI client, accessible UI components, browser tests and a web CI job.
- Add public `GET /auth/policy` and authenticated `GET /auth/me`. Database schemas stay at their v3.0 revisions.

## Unreleased — v3.0

- Add authenticated conversations, signed context and result follow-ups, a typed tool catalog and reviewed multi-step workflow submission.
- Add opt-in memory, owner review and export, retention controls, preferences and optional offline semantic matching.
- Add bounded calendar schedules and durable occurrence history on SQLite and PostgreSQL. Due desktop proposals require explicit submission and local approval.
- Add assistant schema 30, SQLite import support, restore controls and deterministic assistant evaluations.

## Unreleased — v2.4

- Add a PostgreSQL backend with controlled schema 24 migration, shared rate limits and runtime roles for HTTP, gateways and workers. Keep the SQLite development path.
- Add a durable queue with per-device serialization, worker leases, session fencing and cross-instance socket handoff. Recover uncertain sends without replay.
- Add the `Prefer: respond-async` contract and owner-scoped cancellation before the plan is persisted.
- Add a verified SQLite-to-PostgreSQL importer, PostgreSQL backup and restore procedures, scalable Compose configuration and real PostgreSQL integration tests.
- Initialize the PostgreSQL fixture's ephemeral JWT key before authentication imports; add a fresh-interpreter regression so tests do not depend on private configuration or earlier API tests.

## Unreleased — v2.3

- Require explicit JWT claims, support account-wide logout, and add owner-scoped device listing, credential rotation and revocation.
- Fence WebSocket sessions during credential changes. Apply bounded quota tables, request body and socket limits, structured metadata logs, health checks and authenticated metrics.
- Add migration 23 for credential lifecycle state and legacy audit redaction. Add verified SQLite online backup, restore to a new database and a schema 22 rollback option.
- Add a single-worker Docker backend, Caddy TLS proxy, private user provisioning and dependency advisory checks. Existing user JWTs require a new login after upgrade.

## v2.2

- Persist a validated plan before dispatch, correlate each step with its wire request, and reconcile unfinished work on startup.
- Support owner- and operation-scoped idempotency keys and authenticated workflow history with pagination.
- Add a versioned SQLite migration and simulated tests for concurrent submissions, failures and recovery.

## v2.1 baseline

The core upgrade added strict command validation, multi-step inference, device ownership and hashed device credentials, session-bound WebSocket responses, visible local approval, redacted audit records and bounded execution.
