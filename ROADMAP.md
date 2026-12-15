# Release roadmap

Review priorities with Jagan before beginning each proposed release.

| Version | Scope and dependency | Exit criteria |
|---|---|---|
| v2.1 | Authenticated, validated, consent-based command execution | Baseline regressions pass. Live desktop and provider validation are separate checks. |
| v2.2 | Durable workflows on the v2.1 single-worker execution path | Additive migrations pass, duplicate submissions have one dispatch in tests, recovery never replays an uncertain action. |
| v2.3 local review | Credential revocation, request limits, structured logs, readiness, SQLite backup and recovery, Docker and HTTPS/WSS configuration | Review local implementation, then verify the image, proxy, live provider and Windows agent in a disposable deployment before public exposure. |
| v2.4 local review | PostgreSQL-backed queue, shared quotas, gateway routing and worker leases | Review real PostgreSQL integration and local benchmark, then rehearse the Compose stack, operational recovery and Windows agents. |
| v3.0 local implementation | Opt-in memory, conversation continuations, reviewed plans, typed tools and durable schedules | Review the authenticated API and deterministic evaluations. Rehearse the selected provider, production migration and real-device approval before deployment. |
| v4.0 proposed | Web dashboard, device management, progress, notifications, voice and mobile clients | Accessible authenticated interfaces, clear approvals, platform tests and user acceptance. |
