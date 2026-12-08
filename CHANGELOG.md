# Changelog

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
