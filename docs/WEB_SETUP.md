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

The home screen displays live account and readiness data. Other workspace destinations show their planned milestones. Live desktop, production hosting and native applications are outside this checkpoint.

![DeskBuddy sign-in](v4.1/sign-in.png)
![Authenticated DeskBuddy home](v4.1/home.png)
![Navigation at mobile width](v4.1/mobile.png)
