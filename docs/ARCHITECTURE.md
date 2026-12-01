# Architecture

MeetIntel uses one FastAPI application and one foreground-managed worker thread on a single machine. The React application calls relative API paths so the browser never needs a provider credential. Default operation requires only the core Windows dependency lock.

```mermaid
flowchart LR
  UI[React workspace] -->|same-origin /api| API[FastAPI]
  API --> DB[(SQLite WAL)]
  API --> Q[Persistent job queue]
  Q --> W[Single worker]
  W --> DB
  W --> P[Provider policy]
  P --> R[Local resource lock]
  R --> L[Local adapters]
  P -->|scoped permission and budget| G[Gemini adapters]
```

The database check is the first registered worker handler. Future media and document handlers can use the configured providers on the application state. The API currently exposes library reads, job history, database checks, job cancellation and retry, runtime health, diagnostics and privacy grants. Diagnostic responses use a field allowlist. The worker stores a safe failure category. Browser writes require a custom header and the API has no cross-origin grants.

## Relational ownership

A recording owns its transcript revisions, speakers and live sessions. Revision numbers are unique within each recording. A segment carries a revision, recording, optional speaker and inclusive time bounds in milliseconds. Word rows reference the segment. Transcript edits should create a new revision and new segment identities. A document can attach to a recording and has its own revisions. Each page or slide is uniquely numbered within a revision and owns its extracted elements.

A source reference has exactly one complete identity. SQLite enforces the shapes with a check constraint and composite foreign keys.

| Source | Required identity | Location |
| --- | --- | --- |
| Transcript | Recording ID, transcript revision ID, segment ID | Start and end milliseconds on that version of the segment |
| Document | Document ID, document revision ID, page or slide number | Kind and number on the matching revision's page row |

Generated artifacts cite any number of sources through the artifact-source junction. Mind maps, cards, action items and chat messages can carry artifact provenance. Folders, tags and favourites organize recordings and documents. Source deletion cascades to citations and search entries. Deleting a recording detaches an independently stored document. Deleting an action item preserves independent task and event records.

Search entries hold text, optional embedding bytes and the embedding model identity. FTS5 insertion, update and deletion triggers maintain the external-content index in the same transaction. Ranking, embedding production and retrieval endpoints belong to subsequent phases.

## Queue and resources

Jobs are claimed by an atomic conditional update. The worker runs one handler at a time and holds an OS-backed file lock while executing it. All local provider adapters acquire the same reentrant resource lock. Later OCR and diarization handlers must use this path. The worker owner lock is tied to the database file, while the workload lock is shared by processes using the same data directory. Use one data directory for local inference on the host.

| Transition | Behavior |
| --- | --- |
| queued → processing | Oldest queued job wins. Attempts increment and a start time is recorded. |
| processing → completed or failed | Completion stores a final time and progress or a safe error. |
| processing → interrupted | A new exclusive worker recovers abandoned claims on startup. Queued jobs survive. |
| queued or processing → cancelled | Conditional update ends the attempt. Handlers can observe cancellation through the progress callback. |
| failed, interrupted or cancelled → queued | Explicit retry clears per-attempt fields while preserving the attempts counter and configured limit. |

Retries and late completion writes are conditional on job state and attempt number. Cancellation is cooperative. An active inference call may need to return before the next job can take the workload lock. Set the worker count and local slot count to one on the target laptop. Stopping the process during a check exercises restart recovery.

## Provider boundaries

Batch transcription, live transcription, text generation, local extraction and embeddings have independent protocols under `services/ai/contracts.py`. The configured provider facade is under `services/ai/providers`. Optional imports occur when an adapter is used. The local microphone implementation, Docling extraction and vector generation have extension points. They have no user-facing submit paths in Phase 1.

| Adapter | Verified interface used by the foundation |
| --- | --- |
| Faster Whisper | `WhisperModel.transcribe` returns lazy segments. Consumption stays inside the resource guard and fallback boundary. Configured local model files are required. CPU uses int8. [Upstream](https://github.com/SYSTRAN/faster-whisper) |
| Ollama | Loopback `POST /api/generate` with `stream=false`, `options.num_ctx=4096` and `keep_alive=0`. The approved model tag is `qwen3:1.7b`. [Endpoint](https://docs.ollama.com/api/generate) · [Model](https://ollama.com/library/qwen3:1.7b) |
| Gemini batch | `gemini-3.5-transcribe` on `v1beta`, file upload, `interactions.create`, `output_text` and remote file deletion in a finally block. The adapter requires known-duration audio-only input. [Transcription](https://ai.google.dev/gemini-api/docs/transcribe) |
| Gemini live | `gemini-3.5-transcribe-live`, `aio.live.connect`, 16 kHz mono signed PCM chunks via `send_realtime_input`, finalized `server_content.input_transcription` events. The client controls send and receive concurrently. [Live transcription](https://ai.google.dev/gemini-api/docs/live-api/live-transcribe) |
| Gemini generation | `gemini-3.5-flash-lite`, `models.generate_content` and response text. [Python SDK](https://github.com/googleapis/python-genai) · [Model pricing](https://ai.google.dev/gemini-api/docs/pricing) |

The Google client selects the public Gemini Developer API endpoint explicitly. Its live result iterator follows the SDK's per-turn contract. Call it again for each subsequent turn.

The verified Google pricing page lists free-tier input and output for all three selected IDs. A project operator must independently confirm project eligibility and billing state, then set `GEMINI_FREE_TIER_CONFIRMED=true`. The adapter whitelist covers these exact model IDs. Process environment variables override backend/.env. Keep individual audio and document permissions disabled unless the corresponding outbound transfer is intended.

Offline routes to local providers. Online honors explicit service selections and reports denied or unavailable cloud service. Automatic selects eligible Gemini services when configured and falls back locally on denial or failure. Batch and live selections default to `local`; set the relevant selection to `auto` or `gemini` for cloud routing. A live session can fall back during opening. A failure midstream returns to the caller to avoid replaying already-sent audio.

Provider reservations commit before a request. Optional minute/day request limits and audio-minute budgets use conservative rolling windows. A retry consumes another reservation. Failed or abandoned requests can consume local budget. Every live chunk rechecks permission and reserves duration. These controls cover application calls and do not represent externally billed usage. Google quotas can differ by project. [Rate limits](https://ai.google.dev/gemini-api/docs/rate-limits)

## Schema evolution

Start from an empty database with `alembic upgrade head`. Version 0001 contains the frozen relational schema. Version 0002 installs FTS5 and its triggers. Migrations run on startup under a file lock and enable SQLite foreign keys, WAL and a busy timeout. Review generated migrations before commit, especially composite constraints and manually managed FTS objects. The storage tests exercise upgrade, downgrade, re-upgrade, source ownership and cascading index changes.
