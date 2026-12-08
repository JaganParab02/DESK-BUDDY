# DeskBuddy core upgrade — v2.1 proposal

**Base revision:** `028ff895340b18b665794fb0a4bf23cabe95c58b` on `main`.

This package strengthens the existing prototype. It does not add a dashboard, a mobile app, new remote-control capabilities, memory, Redis, or a distributed deployment.

## Changes

| Area | Change |
|---|---|
| AI pipeline | New `/command/natural` connects the existing AI parser to a sequential workflow of up to five validated actions. |
| Validation | REST and AI share strict discriminated Pydantic schemas. Desktop agent independently verifies action names, arguments, expiry and server URL. |
| Reliability | Session-bound UUID futures, duplicate-session rejection, bounded in-flight requests, timeouts, immediate disconnect resolution and heartbeat presence. |
| Security | Required strong JWT secret, 30-minute JWTs, hashed device tokens, bearer-header agent authentication, local action approval, TLS required for non-loopback agent URLs. |
| Privacy | Redacted backend action/status records; no full command responses or prompts in the new application's own log messages. Explicit local-to-cloud fallback opt-in. |
| Async design | Blocking LLM calls and desktop commands move off event loops. Database operations in the async command path use short-lived thread-local sessions. |
| Installation | Consistent `.env` and SQLite paths, optional static Swagger assets, EmailStr dependency, loopback binding and health check. |
| Tests | Core unit tests, simulated full API integration test and GitHub Actions workflow. |

## Before running

1. Commit or back up your existing work. The upgrade changes authentication and the WebSocket protocol; upgrade the server and agent together.
2. Back up `backend/sqlite.db` and your `.env` privately. Do not upload either to GitHub. Existing logs may contain private data; review and rotate them according to your retention needs.
3. Configure a unique `JWT_SECRET_KEY` (at least 32 characters). Generate a random key; do not reuse the old development key. Old user JWTs will need to be replaced by logging in again.
4. Existing device tokens are migrated to hashes at startup. Keep the original agent token; the migration preserves its validity. An old agent using `?token=...` is no longer compatible. If old credentials or logs have been exposed, rotate/re-enroll devices before use.
5. The default fallback is disabled. If you choose a local model and also explicitly want cloud fallback, set both `FALLBACK_PROVIDER` and `ALLOW_CLOUD_FALLBACK=true`. Review existing `.env` values; `.env.example` does not replace your existing `.env`.
6. Use the updated setup instructions in `README.md`. For remote use, an HTTPS/WSS deployment with certificate verification is required; the default server remains loopback-only.
7. **Intentional behavior change:** all remote actions need explicit approval in the agent's visible terminal. This prototype is not designed for unattended desktop control. If the request expires while awaiting approval, it is rejected.

## Validation checklist

- `python -m compileall -q backend desktop_agent`
- `python -m pytest -q --timeout=30 tests` from `backend/` after installing dev requirements.
- Run the backend and check `/health` and `/docs`.
- Register and log in, enroll a device, and start the updated agent on your own Windows computer.
- Approve a system-status command and then a two-step natural-language workflow. Deny a request and verify no action occurs.
- Disconnect the agent while an HTTP request is pending; verify the result is unknown/failed rather than replayed.
- Verify the agent rejects an expired request and an unauthorized application name.
- Verify logs contain no raw tokens, private prompts or full command results.
- Test the chosen local and cloud model configuration; never turn on cloud fallback without understanding data handling.

## Pending at the v2.1 baseline

- Full live Windows and provider verification; remote TLS/reverse-proxy setup and security review.
- Login/API rate limiting and request size limits at the reverse proxy; refresh/revocation endpoints, explicit device lifecycle/rotation UI, security review of credential storage and backups.
- Durable workflow IDs/step history, request idempotency, recovery across restarts, and queue policy beyond the single-process limits. Timeouts do not imply rollback of actions already executed.
- Per-device permission profiles beyond visible local confirmation, and broader cross-platform support.
- File indexing and paginated search, database migrations beyond the minimal existing-token conversion, and load/penetration testing.

This is a development upgrade, not a claim of production readiness. Do not expose it to the public internet in its current state.

## Upgrading to v2.2

Stop every backend process and take a consistent private SQLite backup (use SQLite backup tooling or copy the closed database with any journal/WAL files). Preserve the matching private configuration. First rehearse on a disposable copy via DATABASE_URL. Start a single worker. Migration 22 adds workflows, workflow_steps, indexes and a migration ledger. Existing users, devices and command audits remain. Startup retains the existing token hashing and presence reset and reconciles unfinished work before accepting requests.

To roll back, stop the worker and restore the pre-upgrade database and matching application/configuration together. Restoring discards updates since the backup, including idempotency reservations. Review externally completed actions before submitting anything again. See [architecture](ARCHITECTURE.md) for outcome_unknown and retention behavior.
