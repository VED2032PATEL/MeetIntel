# Development status

## Phase 6 · productivity and the integrated workspace

Study Tools now includes editable sourced decks, scheduled local review and APKG, CSV and TSV downloads. Tasks supports grounded suggestions, review, completion, a monthly calendar and ICS, CSV and JSON downloads. Both the recording and document viewers expose source-scoped study material, tasks, assistant and maps. Dashboard, Settings and Analytics use persistent local data. [User guide](PRODUCTIVITY.md) · [Interface audit](INTEGRATION_AUDIT.md)

| Check | Observed result on Windows |
| --- | --- |
| Baseline | 92 backend, six frontend and eleven browser tests passed before implementation. |
| Regression | 99 backend tests, six Vitest tests and 13 Edge tests passed with real CPU speech and multilingual embedding checks enabled. TypeScript and the Vite production build passed. Browser coverage includes document-to-task review, downloading an all-day calendar entry, adding and reviewing a sourced card, package download, source navigation and narrow-screen layout. |
| Setup and migration | Windows setup completed in an isolated checkout copy using a project virtual environment, a fresh npm install and a disposable database. Migration 0008 reached head. Alembic found no schema drift and pip reported no broken requirements. Tests also upgraded populated earlier deck and task rows. |
| Audio and connectivity | The API served health, diagnostics, overview, preferences and usage. The pinned public clip produced 22 timed words with base Whisper on CPU and three finalized local live captions. This machine's CUDA path reported a missing `cublas64_12.dll`. |
| Anki compatibility | The official Anki 25.9.2 collection engine imported an exported package and reimported an edited version. One card remained and the updated Unicode answer was present. Desktop Anki was unavailable for a graphical import. |
| Calendar and sharing | Tests parsed ICS with icalendar, checked stable UIDs, all-day DATE values, UTC conversion and daylight-saving boundaries, and exercised ambiguous-date rejection. Third-party calendar account imports were left to the operator. |
| Optional providers | Verification stayed local. No new live Google or Ollama generation was exercised for this phase. New productivity features need no integration credential. |

Run the full Windows regression with the cached optional CPU models:

```powershell
$env:MEETINTEL_REAL_ASR = '1'
$env:MEETINTEL_REAL_EMBEDDINGS = '1'
.\scripts\test.ps1 -Browser
```

With the backend running, use `.\.venv\Scripts\python.exe scripts\smoke_speech.py` and `.\.venv\Scripts\python.exe scripts\smoke_live.py` for the public speech checks. [Anki engine verification and manual desktop import](PRODUCTIVITY.md)

## Phase 5 · retrieval, grounded questions and mind maps

The Search workspace supports current-source keyword, semantic and hybrid retrieval, scoped conversations, cited answers and saved interactive maps. The CPU model and three retrieval modes were exercised against real source material. Edge exercised the deterministic fallback path, a document citation, an audio citation, graph selection, label editing, local Mermaid rendering, and SVG and PNG downloads.

| Verification | Observed result |
| --- | --- |
| Prior functionality | The 81 backend tests and five frontend tests passed on the Phase 4 baseline. One of nine baseline browser tests reloaded a recording before its organization update finished. The test now waits for the saved state before reloading. |
| Full suite | 92 backend tests, six Vitest tests and eleven Edge tests passed with the actual CPU embedding and speech models enabled. TypeScript checking and the Vite production build passed. |
| Windows setup and storage | The running Vite process held a native npm binary open during an in-place clean install. Dependencies were restored with the lockfile and setup passed in an isolated copy with fresh frontend dependencies and a disposable database. Migration 0007 reached head and Alembic reported no schema drift. |
| Local speech | Health and offline diagnostics responded. The public JFK clip produced 22 timed words on CPU and three finalized live captions in the smoke verification. The CUDA library `cublas64_12.dll` was unavailable. |
| Retrieval evaluation | Eight queries over five sources used real CPU MiniLM embeddings, Unicode keyword matching, hybrid ranking and identical scopes. Three questions retain upstream human annotations. The five project-authored judgments await independent review. [Results and provenance](../benchmarks/retrieval/README.md) |
| Provider verification | The local Ollama service and Qwen model were unavailable. No Google processing was authorized or invoked. Both generation paths use the existing structured-output providers. Separate opt-in commands assert the actual provider returned a cited answer and graph. [Run the provider checks](RETRIEVAL.md) |

The real provider smoke is the remaining check for model-generated answer and graph quality on an operator's configured services.

## Phase 4 · document intelligence and generation

Implemented five document formats, local text previews, attachments, immutable document revisions, cited study artifacts, structured provider calls, checkpointed processing and deterministic fallback. Documents default to local-only generation. The recording workspace links to its materials. Study tools includes lecture, meeting and general tasks, revision-aware history, citation navigation, quiz scoring, flashcards and editing.

| Verification | Observed result |
| --- | --- |
| Phase 3 baseline | 71 backend, four frontend and eight Edge tests passed before Phase 4 changes, including real CPU speech recognition. |
| Phase 4 regression | 81 backend tests, five frontend tests and nine Edge tests passed. TypeScript and the Vite production build succeeded. Edge generated document-only study material, followed a citation to the source and removed the document. |
| Clean Windows setup | A disposable Python 3.11 core installation ran the Windows setup script, upgraded SQLite to 0006, passed pip dependency checks and reported no Alembic schema drift. |
| Extraction | PDF page text, scanned-page detection, encrypted PDFs, OOXML slide ordering, notes, tables, Word headings and unsafe package rejection were exercised. Local OCR recovered “Angular momentum is conserved.” from a raster-only PDF using the downloaded English and Hindi fast language packs. |
| Reliability and grounding | Tests covered document revision invalidation, artifact persistence, caching, combined inputs, independent privacy gates, quota exhaustion, invalid JSON, exact quote validation, missing deadlines, complete chunk coverage and retry from validated partial results. |
| Optional integrations | Ollama was unavailable locally. Authenticated Google generation, optional Docling layout inference and MiniLM matching were not run. The model adapters have separate real-provider smoke commands. Structured-output test doubles are confined to tests. |

The first combined regression run encountered a Windows sharing failure while renaming a recording directory. Managed media publication now briefly retries transient Windows sharing errors, and subsequent runs passed. [Windows setup and provider verification](DOCUMENT_INTELLIGENCE.md)

## Phase 3 · live recording, speakers and the recording library

The live workspace records microphone audio to recoverable browser drafts and runs captions on a separate stream. Local Whisper uses multilingual tiny or base on CPU. The Gemini Live adapter supports verbatim interim and finalized captions, independent live consent, session and daily limits, and local fallback in Automatic mode. The library stores recording organization, and the editor saves immutable revisions and exports final timestamps. Optional Community-1 speaker analysis runs offline in a separate environment. [Windows workflows and model access](LIVE_RECORDING.md)

### Verification on December 2, 2026

| Check | Observed result |
| --- | --- |
| Phase 2 baseline | 62 Pytest, three Vitest and four Edge Playwright tests passed before Phase 3 changes, including real CPU batch inference. |
| Phase 3 regression | 71 Pytest, four Vitest and eight Edge Playwright tests passed. TypeScript and the Vite production build succeeded. The backend suite reported one upstream Starlette/AnyIO test-client deprecation warning. |
| Clean Windows installation | Ran the project setup with Python 3.11 and AI dependencies in a disposable checkout. Health and diagnostics responded. Migration reached 0005 and Alembic found no schema drift. |
| Real local inference | The standalone live WebSocket smoke produced three finalized tiny-model captions from the checksum-verified JFK clip. The base batch smoke produced 22 timed words on CPU after reporting the unavailable CUDA runtime DLL. These are observations for one clip. |
| Browser capture and recovery | Edge captured public audio using an emulated microphone, streamed PCM, displayed real captions and saved playable audio. Tests verified pause/resume, reload recovery after a caption outage, denied permission and device disconnection. |
| Editing and organization | Verified revision isolation, stale-edit rejection, word-timing invalidation, Unicode subtitle formatting and deletion. Edge edited the real transcript, reopened an earlier revision, saved a folder and tags, and restored a library filter on reload. |
| Cloud and diarization coverage | Tests exercised provider events, independent consent, quota fallback, duplicate frames and speaker overlap alignment. A physical microphone, authenticated Google Live session and gated Community-1 inference still require operator verification. |

The running Phase 2 backend must be restarted to register the new HTTP and WebSocket routes. The browser guide includes separate physical microphone, real local inference and explicitly authorized Gemini Live workflows.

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
