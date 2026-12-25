# DeskBuddy deployment and recovery

## v3.0 upgrade and operations

Keep a verified pre-upgrade snapshot. Stop the old API, gateways and workers before switching versions. SQLite applies assistant migrations 30 and 43 during startup. Migration 43 adds notification and category-preference tables. Existing resources begin producing notifications on their next relevant transition. For PostgreSQL, run the existing offline `python -m pg_schema migrate` command with the migration role and configured runtime role before starting all processes on the new version. The assistant has a separate version ledger alongside SQLite core schema 23 or PostgreSQL core schema 24. Roll back using the pre-upgrade snapshot. Keep newer data separately for reconciliation.

The configured provider and model variables apply to conversation and planning. Local ranking works out of the box. To add semantic matching, set `ASSISTANT_WORD_VECTORS` to a trusted local UTF-8 JSON object mapping lower-case words to equal-length numeric vectors. Limits are 8 MB, 50,000 words and 300 dimensions. Restart after replacing the vocabulary. Secure schedule data, memory exports and backups with filesystem permissions, encrypted storage and an explicit backup expiry policy.

Deleting a note removes it from active retrieval. Previously exported data, client-held conversation context, copies already sent with consent and older snapshots have their own lifetimes. Restore resets credentials, disables persistent memory retrieval and pauses active schedules. Review saved data and remove entries deleted since the snapshot before enabling memory again. Reauthorize schedules with a new specification after restoring. Reminders and proposals appear in the authenticated history API; polling clients provide notification delivery.

## PostgreSQL deployment for v2.4

Use PostgreSQL 16 or newer and Python 3.11 or newer. For a local process deployment, set `DATABASE_URL` to a PostgreSQL URL, provide credentials through a private environment or libpq configuration, and run `python -m pg_schema migrate` from `backend/`. Run `python -m worker` independently, then start `python -m serve`. The default ASGI role serves both HTTP and WebSockets. Select `DESKBUDDY_ROLE=api` or `gateway` to split them. Use a verified PostgreSQL TLS configuration for remote database traffic. SQLite retains its prior single-process deployment below.

For the Compose stack, keep all real values in private env files. Set `DESKBUDDY_DOMAIN`, a bootstrap `POSTGRES_PASSWORD`, a distinct `DESKBUDDY_DB_PASSWORD`, and `DESKBUDDY_QUEUE_KEY` in the Compose environment. Generate the queue key using `secrets.token_urlsafe(32)`. All replicas use the same key, JWT secret and rate settings. Compose starts the PostgreSQL migrator ahead of application roles and grants the runtime role DML permissions plus read-only access to the version ledger. The initializer creates the runtime role on an empty PostgreSQL volume. On a separately managed database, provision and configure that role before migration. Set `PG_RUNTIME_ROLE` for the migrator to grant the same permissions.

```sh
docker compose -f compose.scalable.yaml config --quiet
docker compose -f compose.scalable.yaml build migrate
docker compose -f compose.scalable.yaml up -d --scale api=2 --scale gateway=2 --scale worker=2
docker compose -f compose.scalable.yaml ps
docker compose -f compose.scalable.yaml exec api python -m provision_user
```

Caddy discovers replicas on the private ingress network and forwards the agent path to gateways. Application roles trust forwarding only from Caddy's ingress IP and their local health probe. The proxy publishes loopback ports by default. For a local rehearsal, use a hostname resolving to the host and a certificate trusted by the test client. A public hostname requires operator-verified DNS, firewall rules, and certificate issuance. Docker DNS arranges discovery, and Compose reports per-container readiness. Caddy's DNS-backed upstreams can temporarily include starting or unhealthy replicas. Treat transient routing failures as errors and consult the workflow ID or idempotency key before resubmitting. PostgreSQL and Caddy are single instances in this Compose topology.

| Setting | Default and purpose |
|---|---|
| `DB_POOL_SIZE` | 8 connections per process, with no overflow. Size the database connection budget for every role and reserve headroom for maintenance. |
| `QUEUE_CAPACITY` | 256 active jobs and unread reply mailboxes. New submissions receive HTTP 503 when full. |
| `QUEUE_MAX_AGE` | 120 seconds for work awaiting a claim. |
| `WORKFLOW_LEASE_SECONDS` | 15 seconds, renewed by the worker. Database time governs expiration. |
| `WORKFLOW_HTTP_WAIT` | 300 seconds for a synchronous caller. A 504 after acceptance includes a workflow ID. Check history before retrying. |
| `WORKER_CONCURRENCY` | Two workflows per worker and at most one claimed workflow per device across all workers. |
| `RATE_LIMIT_WINDOW` | Shared quota window in seconds, 60 by default. Use one value on all replicas. |
| `QUEUE_ENCRYPTION_KEY` | Dedicated 32-byte key in URL-safe base64. Drain jobs and stop replicas before rotating it. |

Check public liveness and readiness before exercising commands. Provision two test devices and connect the Windows agent in visible mode with `DESKBUDDY_WS_URL=wss://your-host/ws/agent/`. Submit a structured request and a mocked or approved natural-language request through different API replicas. Approve one and deny one. Rotate a connected device through a different API replica, then test revocation while awaiting local approval. Assert that the old token cannot reconnect and that the pending workflow is unknown when execution was uncertain. A device that needs access again must re-enroll. Confirm shared idempotency across replicas before introducing additional traffic.

### SQLite cutover and PostgreSQL rollback

1. Rehearse using a disposable schema-23 SQLite snapshot and a fresh PostgreSQL target. Apply schema 24 with `python -m pg_schema migrate`.
2. Pause all SQLite producers and the old backend for the final cutover. Take and verify a fresh SQLite snapshot using the existing backup tool. Keep the old worker stopped until cutover or rollback has been decided. Pause target application traffic as well.
3. Run `python -m pg_schema import-sqlite path/to/snapshot.db --dry-run`. Review the table counts. Then run the same command with `--maintenance-confirmed` in place of `--dry-run`. The final import acquires a SQLite writer reservation and exclusively locks the initialized empty PostgreSQL tables. It rejects incompatible schemas and non-empty targets. The transaction preserves recorded identities, timestamps, credentials, and relationships. It reconciles unfinished work and resets sequences. Dry run rolls back.
4. Start the new workers and backend processes, confirm readiness, then switch ingress. Keep the matching JWT key if existing tokens and idempotency fingerprints are to remain valid. Native agents reconnect to the new gateways.
5. For rollback, stop the PostgreSQL application roles and retain their database and history. Restore the pre-cutover SQLite snapshot to a new file using the SQLite backup tool and start the SQLite service against that file. Restore revokes restored device enrollments and invalidates user access tokens. Reconcile post-cutover actions against the retained PostgreSQL history before sending any request again. The restored SQLite snapshot omits operations committed after the cutover.

### PostgreSQL backup and recovery

Use a private libpq service configuration and an access-controlled encrypted backup destination. Choose retention based on recovery objectives, such as 14 daily and 4 weekly verified dumps, and expire older archives only after the replacement archive passes verification. In the example below, `deskbuddy-backup` and `deskbuddy-restore` are libpq service names with the latter targeting a fresh, empty database. Keep the four coordination table definitions for schema compatibility and omit their ephemeral data. The workflow ledger, credential digests and migration history remain in the archive.

```sh
PGSERVICE=deskbuddy-backup pg_dump --format=custom --file=deskbuddy-YYYYMMDD.dump \
  --exclude-table-data=public.deskbuddy_jobs --exclude-table-data=public.deskbuddy_device_routes \
  --exclude-table-data=public.deskbuddy_workers --exclude-table-data=public.deskbuddy_quotas
pg_restore --list deskbuddy-YYYYMMDD.dump
PGSERVICE=deskbuddy-restore pg_restore --exit-on-error --single-transaction \
  --no-owner --no-privileges --dbname=service=deskbuddy-restore deskbuddy-YYYYMMDD.dump
python -m pg_schema reset-restored
```

For the final command, point `DATABASE_URL` at the restored database with maintenance privileges. Keep the API, workers and gateways stopped. The reset clears coordination state, invalidates user sessions, revokes restored device credentials and reconciles active workflows without replay. Run the migrator with `PG_RUNTIME_ROLE` to reapply access grants where required. Verify schema, data counts and recovery status before admitting traffic. Logical dumps exclude queue ciphertext. For physical backups or point-in-time recovery, protect WAL and reapply the same credential and queue reset before the restored server accepts connections.

## SQLite deployment and recovery for v2.3 and v2.4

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
