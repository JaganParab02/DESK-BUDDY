# DeskBuddy v2.3 deployment and recovery

## Configuration

Use Python 3.11 or newer. The supported backend entry point is `python -m serve` from `backend/`. It binds to loopback, uses one worker, applies the transport limits, disables access logs and trusts forwarded headers only from `TRUSTED_PROXY_IPS`. Development opens account registration by default. Production closes registration and disables interactive API documentation.

Keep configuration in a private env file outside the image. Generate `JWT_SECRET_KEY` with `python -c "import secrets; print(secrets.token_urlsafe(48))"` and store it securely. Production also requires an absolute SQLite file URL, exact `ALLOWED_HOSTS` and explicit trusted reverse-proxy IPs. Configure `CORS_ORIGINS` only for browser clients that require cross-origin requests. List exact HTTPS origins separated by commas. Keep the inference endpoint reachable only across a trusted private network or through TLS. In Docker, Ollama on the host requires an explicit reachable address because localhost is inside the container network namespace.

| Settings | Defaults and behavior |
|---|---|
| `REGISTRATION_OPEN`, `JWT_MINUTES` | Production registration is closed. Access JWTs expire after 30 minutes by default, with a maximum of 60 minutes. |
| `API_RATE`, `AUTH_RATE`, `AUTH_ACCOUNT_RATE`, `USER_RATE` | 180 HTTP requests per client IP, 20 combined login and registration requests per IP, 10 login attempts per account and 120 requests per authenticated user, each within a 60-second window. |
| `COMMAND_RATE`, `DEVICE_RATE` | 30 submissions per user and per owned device within 60 seconds, shared across structured and natural commands. Retries consume quota. |
| `WS_CONNECT_RATE`, `WS_MESSAGE_RATE`, `WS_CAPACITY` | 30 upgrades per IP and per authenticated device within 60 seconds, 180 messages per device within 60 seconds and 128 concurrent socket admissions. |
| `RATE_LIMIT_KEYS` | 8,192 entries each for IP and identity limiters. New keys wait for expiry when the table fills. HTTP quota failures include `429` and `Retry-After`. A WebSocket upgrade may also return HTTP `429`. |
| `HTTP_MAX_BODY_BYTES`, `HTTP_BODY_TIMEOUT`, `HTTP_CONCURRENCY` | 16 KiB, 10 seconds and 64 active HTTP requests. The application counts bytes even without a Content-Length header. |
| `WS_MAX_BYTES`, `WS_IDLE_TIMEOUT`, `WS_LIFETIME` | 256 KiB per message, 75 seconds of idle time and 24 hours maximum connection lifetime. The native agent normally sends a heartbeat every 20 seconds. |
| `COMMAND_TIMEOUT`, `INFERENCE_TIMEOUT` | 30 seconds each by default. The command timeout is capped at 55 seconds to fit the agent's expiry window. |
| `LOG_LEVEL` | JSON events go to standard error. Default severity is INFO. Configure retention at the process supervisor or Docker daemon. |

Fixed windows and counters reset on backend restart. Users behind a shared IP share the pre-authentication allowance. Logs include server-generated request, workflow and session IDs, safe route templates, status and timing. They omit query strings, credential values, prompts, command arguments, provider exception text and full results. The authenticated `GET /ops/metrics` endpoint provides process-wide counts, active device/workflow gauges and cumulative request latency. Treat these metrics as installation-level information visible to logged-in users.

## Docker, HTTPS and WSS

The Compose backend runs as UID 10001 with a read-only root filesystem and a writable `/data` volume. Caddy has the external HTTP and HTTPS listeners. The backend shares Caddy's network namespace and listens only on 127.0.0.1:8000. Caddy terminates TLS, supplies the observed client address, forwards the scheme, adds HSTS and proxies WebSocket upgrades. The backend port has no host mapping. The Compose defaults publish Caddy on host loopback. To use a public certificate in an authorized deployment, point DNS at the host and configure `DESKBUDDY_BIND_IP` and the firewall so the selected ACME challenge can reach Caddy. For an isolated rehearsal, configure Caddy with a certificate trusted by the test client.

Set `DESKBUDDY_DOMAIN` to the HTTPS hostname and optionally point `DESKBUDDY_ENV_FILE` at a private env file. Compose overrides the mode, proxy trust, allowed host and SQLite path. On a disposable deployment:

```sh
docker compose config --quiet
docker compose build backend
docker compose up -d
docker compose ps
docker compose exec backend python -m provision_user
```

Wait for a healthy backend before provisioning. The CLI prompts for the password and never displays it. Verify `/health/live` and `/health/ready` through HTTPS and check that plain HTTP redirects to HTTPS. Review `docker compose logs backend` for startup and schema events. Keep certificate and database volumes when recreating containers.

For an approved manual Windows rehearsal, use a disposable user and device. Sign in over HTTPS and enroll a device. In a visible PowerShell terminal on that device, run:

```powershell
$env:DESKBUDDY_WS_URL = "wss://deskbuddy.example.test/ws/agent/"
python main.py --server DEV_YOUR_DEVICE_ID
```

Enter the device token at the hidden prompt. Use a valid trusted certificate. Submit a system status request, approve one prompt, deny another and verify history. Rotate the credential and check that the old socket closes and its token cannot reconnect. Stop the old agent, restart with the new token and retest. For revocation during a pending request, revoke the device before approving it. The in-flight outcome should be unknown and later steps skipped. After the terminal observes a closed connection, pending local approval cannot trigger the action. Already running actions may still complete locally. Re-enroll to obtain a new ID after revocation.

## Backup and restore

From `backend/`, use the SQLite online backup API through the CLI. Use a private destination dedicated to one installation with sufficient free space and restricted filesystem permissions. Keep an encrypted off-host copy. Retention keeps the newest `--keep` snapshots and leaves unrelated files alone.

```sh
python -m db_backup backup /private/deskbuddy.db /private/backups --keep 14
python -m db_backup verify /private/backups/deskbuddy-TIMESTAMP-ID.db
python -m db_backup restore /private/backups/deskbuddy-TIMESTAMP-ID.db /private/recovered.db
```

In Compose, run these commands with `docker compose exec backend` using `/data/deskbuddy.db` and `/data/backups`. Export verified snapshots using `docker compose cp` to protected storage. The CLI checks SQLite integrity, foreign keys and the migration ledger before publishing a snapshot. Restore validates a staged database and publishes it to a **new** path. Use NTFS or a Linux filesystem supporting hard links. Windows operators should use a directory with restricted ACLs. Avoid copying the active database file or its WAL separately.

To switch to a restored database, stop the old worker, keep its database intact and point `DATABASE_URL` at the new file. In Compose, keep the proxy running and use `docker compose run --rm --no-deps backend python -m db_backup restore /data/backups/deskbuddy-TIMESTAMP-ID.db /data/recovered.db` with the backend stopped. Set `DESKBUDDY_DATABASE_URL=sqlite:////data/recovered.db` before recreating the backend. The restore invalidates JWTs and revokes all restored device enrollments because the snapshot can predate revocation. Sign in again and re-enroll the devices that should retain access. Startup converts outstanding dispatch markers to unknown and skips queued work. Compare actions and idempotency keys from after the snapshot with live effects before sending anything again.

## Upgrade and rollback

1. Verify a private pre-upgrade backup and rehearse the upgrade on a disposable copy. Stop the old worker before pointing v2.3 at the live database.
2. Start one v2.3 worker. Migration 23 adds the user revocation version and device revocation timestamp, and projects legacy command audits down to action and outcome metadata. Existing users, active device token digests and workflow records are retained. Existing user JWTs require a fresh login. Historical log files and backups made before migration can still contain private data.
3. Confirm readiness, login, history and the Windows agent rehearsal before allowing production traffic.
4. For a v2.2 rollback, stop v2.3 and preserve its database. Use the v2.3 tool with `restore OLD_SCHEMA_22_BACKUP NEW_ROLLBACK_DATABASE --rollback-v22` to build a sanitized schema 22 copy with unusable old device tokens. Generate and configure a **new JWT signing key** before starting the v2.2 worker against that copy. Re-enroll devices and sign in again. Data and idempotency reservations created after the snapshot remain in the retained v2.3 database. Compare that record and any external side effects before resubmitting commands. Keep a rolled-back v2.2 service isolated.

## Verification still required

The private localhost rehearsal verified Caddy TLS and WSS with certificate validation and a simulated agent. Use a disposable deployment to verify CA issuance and renewal, graceful container shutdown, the chosen live provider, a real Windows agent and a representative migration/restore. The deployment remains single-worker. A successful application test or dependency scan covers only the tested code and dependencies. Base-image, host and proxy vulnerability scans belong to deployment verification.
