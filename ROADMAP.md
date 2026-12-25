# Release roadmap

Review priorities with Jagan before beginning each proposed release.

| Version | Scope and dependency | Exit criteria |
|---|---|---|
| v2.1 | Authenticated, validated, consent-based command execution | Baseline regressions pass. Live desktop and provider validation are separate checks. |
| v2.2 | Durable workflows on the v2.1 single-worker execution path | Additive migrations pass, duplicate submissions have one dispatch in tests, recovery never replays an uncertain action. |
| v2.3 local review | Credential revocation, request limits, structured logs, readiness, SQLite backup and recovery, Docker and HTTPS/WSS configuration | Review local implementation, then verify the image, proxy, live provider and Windows agent in a disposable deployment before public exposure. |
| v2.4 local review | PostgreSQL-backed queue, shared quotas, gateway routing and worker leases | Review real PostgreSQL integration and local benchmark, then rehearse the Compose stack, operational recovery and Windows agents. |
| v3.0 local implementation | Opt-in memory, conversation continuations, reviewed plans, typed tools and durable schedules | Review the authenticated API and deterministic evaluations. Rehearse the selected provider, production migration and real-device approval before deployment. |
| v4.1 verified on feature branch | Authentication, typed API transport, responsive shell and connected home | Commit `9abdbfd` passed [hosted CI](https://github.com/JaganParab02/DESK-BUDDY/actions/runs/49865027251). |
| v4.2 merged to main | Dashboard, conversations, devices, reviewed plans, workflows, memory, schedules and settings | Merged at `b82466f`. See [implementation record](PROGRESS.md). |
| v4.3 local review | Live updates and notifications | Verify owner delivery, migration, deduplication and reconnect behavior locally. Owner approval gates publication and v4.4. |
| v4.4 planned | Mobile companion | Verify native builds, authentication and platform behavior. |
| v4.5 planned | Consent-aware voice | Verify transcription, speech and user controls. |
| v4.6 planned | Final integration and release verification | Verify cross-platform workflows and deployment before release approval. |
