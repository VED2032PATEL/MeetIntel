# MeetIntel

**Hybrid AI-Powered Lecture and Meeting Intelligence System**

MeetIntel is a local-first Windows application for turning recordings and lecture materials into searchable knowledge. Phase 1 delivers the workspace, database, processing queue and provider boundaries. It runs without credentials, Docker, an NVIDIA GPU or an inference server.

![MeetIntel dashboard showing an empty library, processing queue and offline runtime](docs/workspace.png)

## Run locally

Use 64-bit Python 3.11, Node.js 22.12 or later, npm and PowerShell. Setup downloads locked packages into the checkout. It creates a project virtual environment, copies the example configuration on first run and applies migrations. It preserves an existing backend/.env.

```powershell
.\scripts\setup.ps1
.\scripts\start.ps1
```

If Python 3.11 is available as a standalone executable, pass its full path with `setup.ps1 -Python "C:\path\to\python.exe"`. The launcher prints both local addresses and supervises both processes. Press Ctrl+C in that terminal to stop them. If a port is already occupied, inspect the service logs in `.local/logs`.

Open the [dashboard](http://127.0.0.1:5173). Run **Run database check** to enqueue an actual SQLite integrity check. Refresh the page or restart the application to see its persisted state. Settings shows the effective runtime configuration and independent consent controls. The other navigation destinations describe their current availability. [Feature matrix](docs/FEATURE_MATRIX.md)

## Verify

Run diagnostics in a second terminal while the application is running. The test suite starts its own isolated backend for browser tests. Windows browser tests use the installed Microsoft Edge browser. Set `$env:MEETINTEL_BROWSER='chrome'` to select an installed Chrome instead.

```powershell
.\scripts\diagnostics.ps1
.\scripts\test.ps1 -Browser
.\.venv\Scripts\python.exe -m alembic -c backend/alembic.ini current
.\.venv\Scripts\python.exe -m alembic -c backend/alembic.ini check
```

The browser calls the backend through Vite's same-origin `/api` proxy. Direct endpoints are available at [health](http://127.0.0.1:8000/api/health) and [diagnostics](http://127.0.0.1:8000/api/diagnostics). The app uses loopback addresses by default.

## Data and privacy

Offline mode is the initial setting. The base installation downloads no model weights. Relative database and data paths resolve against the repository root from any working directory. SQLite stores timestamps in UTC. Both the database and the data directory can be overridden independently with `DATABASE_URL` and `DATA_DIR`.

**For a OneDrive checkout**, point both paths at an unsynced local folder before adding private material. For example, set these process environment variables in the PowerShell session used for setup and startup. Keep secrets in the process environment if the checkout itself is synced. Git ignore rules have no effect on OneDrive.

```powershell
$privateData = Join-Path $env:LOCALAPPDATA 'MeetIntel/data'
$env:DATA_DIR = $privateData
$env:DATABASE_URL = 'sqlite:///' + (Join-Path $privateData 'meetintel.db')
```

Cloud access requires an eligible free-tier project, operator confirmation, a configured key, cloud enablement, a matching service selection and consent for every data type involved. Permissions are independent for transcript text, recorded audio, live microphone audio and extracted documents. **ALLOW_PAID_API=false is a MeetIntel application policy. External Google project billing and quotas are controlled in Google AI Studio and Cloud Console.** Setup never enables billing or purchases credits. Google publishes model-specific terms and limits for the free tier. [Google pricing](https://ai.google.dev/gemini-api/docs/pricing) · [Rate limits](https://ai.google.dev/gemini-api/docs/rate-limits)

## Repository guide

| Area | Responsibility |
| --- | --- |
| `backend/app` | FastAPI, SQLite models, provider policy, resource locks and persistent worker |
| `backend/alembic` | Frozen schema revisions and the FTS5 index |
| `frontend/src` | React routes, responsive layout, typed API client and status polling |
| `scripts` | Windows setup, launch, diagnostics, tests and opt-in provider probes |
| `backend/tests`, `frontend/e2e` | Storage, privacy, queue, API and real browser regression coverage |
| `data` | Ignored local storage |
| `benchmarks`, `tests/fixtures` | Evaluation and test-data conventions |

[Architecture and provider contracts](docs/ARCHITECTURE.md) · [Development status and optional verification](docs/DEVELOPMENT_STATUS.md) · [Contributor instructions](AGENTS.md) · [Third-party notices](THIRD_PARTY_NOTICES.md)
