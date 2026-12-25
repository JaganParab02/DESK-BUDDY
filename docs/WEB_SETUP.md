# DeskBuddy web review

Use Node 22.12 or newer in the 22.x line, npm and a Python 3.11 interpreter with `backend/requirements-dev.txt` installed. The following PowerShell commands use the existing project test environment. On a fresh checkout, create a virtual environment at the indicated path and install those requirements first.

## Start a disposable workspace

From the repository root, start the loopback API in one terminal. It creates a temporary SQLite database and a new signing key. Stop it with Ctrl+C when finished.

```powershell
.\.venv\ci-repair\Scripts\python.exe web/scripts/test_backend.py
```

In a second terminal, start the web app.

```powershell
cd web
npm.cmd ci
$env:DESKBUDDY_DEV_API = 'http://127.0.0.1:18741'
npm.cmd run dev
```

Open [the local workspace](http://127.0.0.1:5173). Choose **Create an account**, register with synthetic credentials, then sign in. Verify the username, session expiry and backend status. Change appearance through the account menu, narrow the viewport, open the navigation drawer and visit a planned section. Sign out and confirm that a protected URL returns to sign-in. To check recovery from an outage, stop the disposable backend while signed in and choose **Check connection**.

## Configuration and build

The default browser API prefix is `/api`. The Vite development proxy forwards it to `http://127.0.0.1:8000` unless `DESKBUDDY_DEV_API` is set. For an explicit browser-visible endpoint set `VITE_API_BASE` at build time as illustrated in `web/.env.example`. Use HTTPS for remote APIs and configure the backend's allowed origins for cross-origin access. All `VITE_` values are public. Serve `web/dist` over HTTPS with SPA fallback and forward `/api/*` to the backend with the prefix stripped.

From `web/`, with both manual servers stopped:

```powershell
$env:PYTHON = (Resolve-Path '../.venv/ci-repair/Scripts/python.exe').Path
npm.cmd run contracts
npm.cmd run format:check
npm.cmd run lint
npm.cmd run typecheck
npm.cmd test
npm.cmd run build
npm.cmd audit
npx.cmd playwright install chromium
npm.cmd run e2e
```

Alternatively, set `PLAYWRIGHT_CHROMIUM_EXECUTABLE` to an installed Chromium or Edge executable. Playwright starts isolated servers on ports 18741 and 15173 and uses synthetic accounts. Set `E2E_CAPTURE=1` to refresh the review images. The browser suite covers layout, keyboard interaction, account changes, revocation, expiry and selected WCAG rules.

## Source layout

| Path in `web/` | Responsibility |
|---|---|
| `src/main.tsx` | Router, authentication screens, session lifecycle and workspace |
| `src/ui.tsx`, `src/style.css` | Shared controls, themes and responsive layouts |
| `src/api/client.ts`, `src/api/schema.ts` | Fetch transport and generated backend contracts |
| `scripts/contracts.mjs` | Export and regenerate TypeScript from the Python API |
| `scripts/test_backend.py` | Disposable local backend |
| `src/api/client.test.ts`, `tests/shell.spec.ts` | Unit and browser integration coverage |

## Review the v4.2 journeys

For a review with deterministic inference, append `--mock-provider` to the disposable API command above. The browser suite always selects that mode. A standalone provider-free review can cover enrollment, device presence, schedules, preferences and memory with the agent offline.

1. Sign in and inspect the dashboard. Follow **Talk to your assistant**. Create independent conversations, rename one, search its transcript, and switch between threads. Reloading ends the browser session. Including recent text and sharing saved memories each require a separate per-turn selection.
2. In **Devices**, enroll a synthetic device and close the one-time credential dialog. The page shows last-seen time and links to device-specific workflow history. The browser suite uses a simulated WebSocket device to review a status plan, confirm its submission and ask a contextual question about the signed result. Run `npm.cmd run e2e` from `web/` to exercise these steps without a live desktop.
3. In **Memory**, enable storage, set retention, create a short label, edit it, review proposals, search and export. In **Settings**, save a language, response length, timezone or default device. Preferences follow the same consent, retention and erasure rules as other saved memories.
4. In **Schedules**, create a future reminder in an IANA timezone. Review the backend's next occurrence, pause, resume or edit it. Due entries appear in the inbox after refreshing the agenda. Due desktop proposals have a separate submission step and require visible local approval.
5. In **Workflows**, inspect a workflow's target, creation and finish times, ordered steps and final status. The PostgreSQL backend can identify planning and offers cancellation before plan commitment. SQLite exposes the ledger states it can establish.

Set `V42_CAPTURE=1` for the Playwright run to refresh the v4.2 screenshots. The live provider, production hosting, native applications and a real desktop agent have separate verification requirements.

![Dashboard](v4.2/dashboard.png)
![Devices](v4.2/devices.png)
![Reviewed plan](v4.2/review.png)
![Schedule agenda](v4.2/agenda.png)

### v4.1 foundation screenshots

![DeskBuddy sign-in](v4.1/sign-in.png)
![Authenticated DeskBuddy home](v4.1/home.png)
![Navigation at mobile width](v4.1/mobile.png)

## Review v4.3 live updates

1. Start the disposable backend and web app as described above, sign in and enroll a synthetic device. The agent can remain offline. Open **Notifications** and find **Device enrolled** within the next refresh interval.
2. Follow **Open related resource** to its device. Return to the center, mark the event as read and verify the unread count. Turn off the credential category and save to mute future enrollment, rotation and revocation notices.
3. To review reconnect, keep one signed-in tab on the center. Enable the credential category. Sign into the same test account in another tab, enroll a second device, then return to the first tab. It fetches the latest unread count and list when it becomes visible.
4. To review native alerts in a supported secure browser, choose **Enable browser alerts** and grant permission. An existing notification establishes the initial state. A subsequent event may display a browser notification while the signed-in tab is active. Denying permission leaves the center available. Closing or suspending the page pauses delivery until the next signed-in read.

Run `npm.cmd run e2e` in `web/` for automated offline and permission checks. Set `V43_CAPTURE=1` to refresh the notification-center screenshot.

![Notification center after reconnect](v4.3/notifications.png)
