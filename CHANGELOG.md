# Changelog

## Unreleased — v2.2

- Persist a validated plan before dispatch, correlate each step with its wire request, and reconcile unfinished work on startup.
- Support owner- and operation-scoped idempotency keys and authenticated workflow history with pagination.
- Add a versioned SQLite migration and simulated tests for concurrent submissions, failures and recovery.

## v2.1 baseline

The core upgrade added strict command validation, multi-step inference, device ownership and hashed device credentials, session-bound WebSocket responses, visible local approval, redacted audit records and bounded execution.
