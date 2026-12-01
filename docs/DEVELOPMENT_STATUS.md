# Development status

## Phase 2 · hybrid speech recognition and media processing

### Verification on December 2, 2026

| Check | Observed result |
| --- | --- |
| Phase 1 baseline | 31 backend, three frontend and three browser tests passed before implementation. |
| Phase 2 regression suite | 62 Pytest tests, three Vitest tests and four Playwright tests passed. The backend suite emitted one upstream Starlette/AnyIO test-client deprecation warning. Type checking and the production build succeeded. |
| Ingestion | Generated MP3, WAV, M4A, FLAC, OGG, WebM, MP4, MKV and MOV files decoded successfully. The video fixtures contained both video and audio. Empty, corrupt, mismatched and oversized inputs were rejected. |
| Storage and playback | Migrations reach 0004 with no schema drift. Job cancellation, duplicate prevention, transactional revision persistence, range responses and timestamp seeking passed. Edge uploaded a public speech sample, reloaded the saved transcript and sought to its segment time. |
| Local model | Multilingual Faster Whisper base returned 22 timed words on the pinned JFK speech clip. Automatic device selection recorded the missing cublas64_12.dll and completed on CPU using int8. |
| Cloud adapter | The pinned Google SDK parsed word annotations in its native interaction response type. Tests cover consent, quotas, safe fallback, cleanup failure, chunk offsets, ambiguous overlaps and incomplete responses. Authenticated Gemini inference was not run. |

### Reproduce

Run `scripts/setup.ps1`, download the multilingual base model with `scripts/download_model.py base` using the project Python, and start the app. Run `scripts/smoke_speech.py` with that same Python. For the full browser verification, set `$env:MEETINTEL_REAL_ASR='1'` and run `scripts/test.ps1 -Browser`. The smoke command caches the checksum-verified public fixture under the ignored local directory. [Setup, private key entry and cloud authorization](../README.md)

An authorized cloud smoke requires an eligible project, configured request and audio budgets, an API key, the workspace's recorded-audio grant and the explicit `--provider cloud --authorize-google` flags. It accepts only the pinned public clip. Do not substitute personal media. The live Gemini service, successful CUDA inference and Hindi/Hinglish recognition quality remain unverified. The batch API uses synchronous calls; cancellation takes effect at checkpoints and cannot recall audio already transmitted. A cleanup warning in Settings identifies files awaiting another deletion attempt.

## Phase 1 · foundation

The local application is runnable on Windows with Python 3.11 and Node.js 22. The database, API, worker, provider policy and frontend shell are integrated. Upload, microphone capture, document extraction, RAG, generation workflows, exports and evaluation remain scheduled for subsequent phases.

### Verification on December 1, 2026

| Check | Observed result |
| --- | --- |
| Core setup | Locked dependencies installed into a project-local Python 3.11.9 environment and frontend node_modules. Python dependency check passed. |
| SQLite | SQLite 3.45.1, WAL mode and foreign keys enabled. Schema at revision 0002. Alembic reported no schema drift. Upgrade/downgrade/re-upgrade and FTS cascade tests passed. |
| API and UI | The Windows launcher served FastAPI on port 8000 and Vite on port 5173. Both direct and proxied health requests succeeded. Diagnostics reported offline mode, zero granted cloud scopes, one local slot and a running worker. |
| Pytest | 31 passed. The upstream Starlette test client emitted one AnyIO deprecation warning. |
| Vitest and TypeScript | Three API client tests passed. Type checking and the Vite production build succeeded. |
| Playwright | Three real Edge browser tests passed, covering persisted database checks, mobile navigation and a backend outage. |
| Hardware | NVIDIA reported an RTX 3050 Laptop GPU with 4096 MiB VRAM. |
| Optional Windows lock | All 59 installed packages passed the dependency check. PyAV 18.1.1, CTranslate2 4.9.1, Faster Whisper 1.2.1 and Google Gen AI 3.6.1 imported on Python 3.11.9. |
| Local inference | The CPU adapter transcribed a short, locally synthesized English sentence using an existing base.en model. Automatic mode also returned a transcript after falling back to CPU. CUDA-only inference failed while loading cublas64_12.dll. The machine's system libraries were left as configured. |
| Gemini SDK | The installed SDK exposed the batch, generation and streaming methods used by the adapters and accepted the live configuration. Authenticated model calls and live audio remain unverified. |
| External services | Gemini inference requires a confirmed free-tier project, a key and applicable permissions. The local Ollama endpoint was unavailable. |
| Evaluation | No WER, diarization, retrieval, latency or quality benchmark is claimed. |

### Reproduce the application checks

From the repository root, run the setup, test and diagnostics commands in the [README](../README.md). Test data is isolated from the workspace database. The base tests exercise adapter boundaries with test doubles confined to tests. The browser suite submits a real check to an isolated FastAPI worker. The single upstream test-client warning does not affect the observed runtime results.

### Optional provider checks

Install optional libraries only if needed. This step downloads additional Windows wheels for PyAV, CTranslate2, Faster Whisper and the Google Gen AI SDK. Model weights and Ollama are separate. No SDK calls run during application startup.

```powershell
.\scripts\setup.ps1 -WithAI
.\.venv\Scripts\python.exe -c "import av, ctranslate2, faster_whisper; from google import genai; print(av.__version__, ctranslate2.__version__, genai.__version__)"
```

For ASR, supply an existing local CTranslate2-format model directory and a short speech recording. For example, place a multilingual base model in `data/models/whisper-base` and an authorized sample at `data/sample.wav`. Both are ignored by Git. The explicit device probe disables fallback so a successful CUDA test actually uses CUDA. Normal application routing enables CPU fallback by default.

```powershell
.\.venv\Scripts\python.exe scripts/probe_provider.py whisper --device cpu --model-dir data/models/whisper-base --media data/sample.wav
.\.venv\Scripts\python.exe scripts/probe_provider.py whisper --device cuda --model-dir data/models/whisper-base --media data/sample.wav
```

For offline generation, start a locally installed Ollama runtime with the Qwen3 1.7B model available. The probe uses a fixed short prompt and prints only the output length.

```powershell
ollama list
.\.venv\Scripts\python.exe scripts/probe_provider.py ollama
```

For a cloud check, first verify the project's free-tier status and quotas in Google AI Studio. Set `AI_PROVIDER=online`, `ALLOW_CLOUD_PROCESSING=true`, `GEMINI_FREE_TIER_CONFIRMED=true` and supply the API key privately. Keep `ALLOW_PAID_API=false`. Enable only the required scope in backend configuration, restart the app and grant that scope in Settings. The corresponding cloud adapter checks policy again immediately before sending.

| Probe | Required additional configuration and input |
| --- | --- |
| `gemini-text` | `ALLOW_CLOUD_TEXT=true` and transcript text consent. Sends a fixed test prompt. |
| `gemini-batch` | Phase 2 uses the public-clip smoke command, configured local budgets, recorded audio consent and explicit recording authorization. |
| `gemini-live` | `LIVE_TRANSCRIPTION_PROVIDER=gemini`, `ALLOW_CLOUD_LIVE_AUDIO=true` and live microphone consent. Opens and closes an authenticated session without capturing or streaming microphone samples. |

Run only the check for which you intend to contact the provider.

```powershell
.\.venv\Scripts\python.exe scripts/probe_provider.py gemini-text
.\.venv\Scripts\python.exe scripts/smoke_speech.py --provider cloud --authorize-google
.\.venv\Scripts\python.exe scripts/probe_provider.py gemini-live
```

Google controls external billing, quotas, retention and free-tier eligibility. A local allowlist or checkbox cannot disable billing on a Google project. [Pricing](https://ai.google.dev/gemini-api/docs/pricing) · [Rate limits](https://ai.google.dev/gemini-api/docs/rate-limits)

### Dependency maintenance

The committed Python locks target Windows x64 with Python 3.11. The optional lock includes the same core versions. Install the frontend with `npm ci`. To update Python dependencies deliberately, edit the input file, regenerate both locks in a Python 3.11 Windows environment and rerun the full test suite. A developer with uv installed can use these commands.

```powershell
uv pip compile backend/requirements.in --python .venv/Scripts/python.exe --no-header -o backend/requirements.txt
uv pip compile backend/requirements-ai.in -c backend/requirements.txt --python .venv/Scripts/python.exe --no-header -o backend/requirements-ai.txt
```
