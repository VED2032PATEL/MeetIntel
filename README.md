# MeetIntel

**Hybrid AI-Powered Lecture and Meeting Intelligence System**

MeetIntel records, transcribes and organizes lectures and meetings on Windows. Phase 3 adds live microphone captions, recoverable browser recordings, speaker analysis, transcript revisions and subtitle downloads. Local recognition runs on CPU without credentials. [Live recording, diarization and verification](docs/LIVE_RECORDING.md)

Phase 4 adds revisioned document uploads, attached lecture materials, and cited lecture, meeting and interview study artifacts. Core extraction and deterministic summaries work offline. [Document intelligence and provider setup](docs/DOCUMENT_INTELLIGENCE.md)

Use **Study Tools → Flashcard decks and review** to build sourced decks, review due cards and export to desktop Anki. **Tasks** collects grounded suggestions and lets you confirm dates before downloading calendar files. Dashboard and Analytics show local activity. These integrations require no additional API keys. [Productivity and import guide](docs/PRODUCTIVITY.md) · [Interface and endpoint checklist](docs/INTEGRATION_AUDIT.md)

## Run locally

Use 64-bit Python 3.11, Node.js 22.12 or later, npm and PowerShell. Setup downloads locked packages into the checkout. It creates a project virtual environment, copies the example configuration on first run and applies migrations. It preserves an existing backend/.env.

```powershell
.\scripts\setup.ps1
.\.venv\Scripts\python.exe scripts/download_model.py base
.\.venv\Scripts\python.exe scripts/download_model.py tiny
.\scripts\start.ps1
```

If Python 3.11 is available as a standalone executable, pass its full path with `setup.ps1 -Python "C:\path\to\python.exe"`. The launcher prints both local addresses and supervises both processes. Press Ctrl+C in that terminal to stop them. If a port is already occupied, inspect the service logs in `.local/logs`.

Open [Upload](http://127.0.0.1:5173/upload), select a file and choose **Upload and transcribe**. Open the recording to play the normalized audio, inspect the actual provider and device, or seek using a transcript timestamp. Download a multilingual model once while connected. Subsequent transcription loads the cached weights offline. Replace `base` with `tiny` or `small` to install a different size. Setup installs the speech dependencies by default. Use `-CoreOnly` for media import and playback without inference packages. [Feature matrix](docs/FEATURE_MATRIX.md)

### Where to enter your Gemini API key

For this OneDrive checkout, start MeetIntel from PowerShell using the following command. Stop an existing launcher with Ctrl+C first.

```powershell
.\scripts\start.ps1 -PromptForGeminiKey
```

Paste the key at the **hidden prompt** and press Enter. The launcher passes it to the backend process and clears it from the frontend process environment. The prompt writes no key to a file, command history or Git. Settings displays only whether a key is configured. Enter it again after restarting. Keep keys out of chat, frontend configuration and the tracked `backend/.env.example`.

To authorize cloud transcription, use an eligible free-tier project. Configure the following **non-secret** options in the Git-ignored `backend/.env`. Set `AI_PROVIDER=automatic`, `TRANSCRIPTION_PROVIDER=auto`, `GEMINI_FREE_TIER_CONFIRMED=true`, `ALLOW_CLOUD_PROCESSING=true` and `ALLOW_CLOUD_AUDIO=true`. Choose positive limits for `GEMINI_MAX_REQUESTS_PER_MINUTE`, `GEMINI_MAX_REQUESTS_PER_DAY` and `GEMINI_MAX_AUDIO_MINUTES_PER_DAY` after checking your project's quota. Restart, grant **Recorded audio** in Settings and confirm Google processing on the individual recording. Cloud processing stays blocked until these gates pass.

## Search, assistant and mind maps

Open **Search** to look up timestamps, slides, pages, tags and study notes across the local library. The **Assistant** saves source-scoped conversations. **Mind Maps** opens from Search or Study Tools and links diagram topics to their evidence. Keyword search works immediately. To enable multilingual semantic and hybrid search, run the following once after the normal Windows setup.

```powershell
.\.venv\Scripts\python.exe scripts/download_embeddings.py
```

The backend picks up the cached model automatically. Choose **Search → Local index → Reindex library** to request a full rebuild and see progress. [Search, privacy, mind maps and evaluation](docs/RETRIEVAL.md)

## Verify

Run diagnostics in a second terminal while the application is running. The test suite starts its own isolated backend for browser tests. Windows browser tests use the installed Microsoft Edge browser. Set `$env:MEETINTEL_BROWSER='chrome'` to select an installed Chrome instead.

```powershell
.\scripts\diagnostics.ps1
.\scripts\test.ps1 -Browser
.\.venv\Scripts\python.exe -m alembic -c backend/alembic.ini current
.\.venv\Scripts\python.exe -m alembic -c backend/alembic.ini check
```

To verify a real local model through the running API, execute `.\.venv\Scripts\python.exe scripts/smoke_speech.py`. This downloads or reuses a checksum-verified public speech clip, checks word timestamps and playback, then deletes its test recording. For the real-model browser test, prepare the fixture with `scripts/smoke_speech.py --prepare-only` using the project Python, set `$env:MEETINTEL_REAL_ASR='1'` and run `.\scripts\test.ps1 -Browser`. Only the explicitly authorized command `.\.venv\Scripts\python.exe scripts/smoke_speech.py --provider cloud --authorize-google` sends the public clip to Gemini. [Verification results](docs/DEVELOPMENT_STATUS.md)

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
