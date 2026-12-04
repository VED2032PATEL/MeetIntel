# Architecture

## Retrieval, answers and maps

Migration 0007 adds a revision-aware passage index, an optional FTS5 mirror, vector chunks and JSON storage for scoped conversations and validated graphs. SQLite triggers mark the corpus dirty in the same transaction as each source change. Reads synchronize against a consistent WAL snapshot. Source and folder identifiers are allocated monotonically so deleting material cannot redirect historical citations to another import. The idle worker updates the index through the existing persistent queue and exclusive workload lock.

Search ranks FTS5 matches by BM25, scores local normalized embedding windows with NumPy, and fuses the two passage rankings. The assistant reuses the existing generation policy and quota accounting. Each substantive model claim must identify a supplied source and quote a substring of its context. Map generation validates a bounded single-root hierarchy plus independent cross-links. The browser creates diagram syntax from that data and rebuilds the output using an allowlist of SVG drawing elements. [Retrieval implementation and verification](RETRIEVAL.md)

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

The worker runs database checks and batch transcription jobs. Diagnostic responses use a field allowlist. Browser writes require a custom header and the API has no cross-origin grants.

## Recording lifecycle

1. `POST /api/recordings` streams the raw binary body to a private staging directory. Query fields include title, extension, mode, transcription options and a recording-specific consent flag. The server enforces the byte limit during transfer. `transcribe=false` stores an import without scheduling inference.
2. PyAV probes allowlisted containers, decodes audio and validates video frames. The audio resampler writes mono 16 kHz PCM WAV. Frame timestamps and inserted silence preserve gaps. The same file drives recognition and HTTP Range playback. The original and derived audio use server-assigned directory names.
3. An import commits its recording and optional job together. A partial unique index permits one active transcription per recording. Jobs store their own settings. A completed attempt commits its revision, words, speakers, segments, provenance and completion state in one transaction. Cancellation wins if it commits first. Failure preserves the recording.
4. Local Whisper uses explicit cached multilingual weights, VAD, configurable beam size and CTranslate2 capability checks. Long files use consecutive ten-minute windows with absolute offsets to bound memory. A failed CUDA attempt releases its model before the CPU retry. The result records the actual device and compute type.
5. Google receives only normalized audio chunks. Each upload and model invocation reserves local request budget; uploaded seconds include overlap and retries. Defaults use ten-minute chunks and two seconds of overlap. Verbatim mode requests word timing and optionally speakers. Speaker identities remain local to each chunk. Missing output, invalid timing, inconsistent annotations and suspicious trailing audio fail the attempt. Matching words and times reconcile overlap; conflicting boundaries are marked for review.
6. Automatic mode may restart the whole recording locally after an eligibility, quota, transport or service failure. Authentication failures, safety restrictions and incomplete content fail the attempt. Synchronous in-flight requests can finish after cancellation; checkpoints prevent further inference or publication and still attempt file deletion. MeetIntel tracks outstanding Google file handles for cleanup in Settings, including after a restart.

| API | Purpose |
| --- | --- |
| `GET /api/recordings`, `GET /api/recordings/{id}` | List imports or read one recording, jobs and latest transcript |
| `POST /api/recordings/{id}/transcriptions` | Start a new revision using selected options |
| `GET /api/recordings/{id}/transcript`, `GET /api/recordings/{id}/playback` | Read timestamps or request a byte range of WAV audio |
| `GET /api/jobs/{id}`, `POST /api/jobs/{id}/cancel` or `/retry` | Inspect and control an attempt |
| `DELETE /api/recordings/{id}` | Remove a recording and its owned local data |
| `GET /api/provider-files`, `POST /api/provider-files/{id}/delete` | Inspect and retry outstanding Google file cleanup |

Revision 0003 adds recording-owned jobs, transcript metadata, reported provider usage and pending file cleanup. Revision 0004 makes the existing recording cascade visible to SQLAlchemy schema reflection. Startup reconciles interrupted filesystem operations only for storage marked as owned by that database.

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

Batch transcription, live transcription, text generation, local extraction and embeddings have independent protocols under `services/ai/contracts.py`. Both batch adapters return the validated `TranscriptResult` schema. Local microphone capture, Docling extraction and vector generation remain extension points.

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

## Live capture and revision protocol

The browser starts MediaRecorder independently of the caption service. A manifest and ordered container chunks live in IndexedDB until import or explicit discard. Saving uses the normal recording ingestion and validation transaction, linked by capture ID. The PCM branch uses a mono AudioWorklet in a 16 kHz AudioContext so the browser resamples the input device. A failed caption stream leaves the recorder active.

1. POST `/api/live` with the workspace header, selected provider, local model, language hint and both session-specific cloud confirmations. The reply contains a random single-use session ID and frame duration. Open `/api/live/{session_id}` over WebSocket from the loopback workspace.
2. Each binary frame has a 16-byte little-endian header followed by signed mono PCM16. The header contains a uint32 sequence number, a uint32 starting sample index and a float64 browser monotonic timestamp in milliseconds at frame capture. Sequence and sample counters start at zero and exclude pauses. At 100 ms a frame contains 1,600 samples. A lower sequence is acknowledged without reprocessing. A gap or malformed frame terminates captions.
3. Send JSON controls with type `pause`, `resume` or `end`. The worklet flushes partial frames before pause and end. The server returns session_id and a monotonic event_id with every JSON event. Types are `connected` (actual provider/model), `status`, `ack` (next_seq), `warning`, `error`, `interim`, `final` and `end`. Interim hypotheses replace the previous hypothesis. Final events append once. The client ignores repeated event IDs.
4. An exclusive local workload lock and a single-thread executor keep Whisper loaded for a session. The CPU decoder uses VAD and word timestamps, offsets overlapping windows onto the streaming timeline and suppresses repeated timed words. Captions report delay after 30 unacknowledged frames. At 120 frames or 512 KB socket backlog the client closes the caption link and keeps recording. The production ASGI server also bounds message size and queue depth.
5. Google sessions use verbatim mode, an optional BCP-47 hint, continuous receive across turns, per-chunk permission and rolling quota checks, and an end-of-input signal. The backend reserves sent audio duration locally. It bounds transient setup retries and drains final captions briefly before closing. The browser measures latency only when capture time can be associated with a caption. Unacknowledged cloud frames are never replayed to a fallback provider.
6. Migration 0005 stores live capture state, timing and the optional saved recording reference. Restart marks open sessions interrupted. Captions remain ephemeral. Saving and final transcription establish recording-relative times against the full independent MediaRecorder track. Each manual edit and speaker analysis creates a new transcript revision under a write transaction. Subtitles read only completed batch-derived revisions.

## Document and generation lifecycle

Migration 0006 adds document privacy, extraction metadata, artifact provenance, lookup keys and validated generation checkpoints. The upload path writes only server-named files below the local documents directory. Package validation precedes registration. The queue uses the same exclusive resource slot for extraction, diarization, speech and generation. Extraction persists pages in reading order. Results become selectable only after the worker completes; retry rebuilds partial pages.

Generation pins the latest selected revisions when the job is created. Each document element and transcript segment receives a stable input ID. Cloud routing intersects the workspace policy, operator configuration, source-local restrictions and the request's per-type confirmations. Each outgoing attempt reserves shared Google quota. Bounded map requests process all selected source text. Large selections also receive hierarchical reduction, while granular map results remain in the artifact. Oversized selections or invalid/incomplete provider output fail visibly. Validated parts are checkpointed to SQLite by request digest for interrupted-job retries.

The persisted artifact includes the task, language, source revision IDs, cited element/segment locators, model and provider, prompt version, parameters, observed usage, latency and fallback reason. Artifact-source joins enforce ownership while a separate immutable locator snapshot preserves the context of deleted sources. Revision comparisons mark stale artifacts when read. The editor excludes manual edits from model cache hits. Connectivity failures can select an eligible local engine; deterministic results remain independently labelled.

[Configuration, installation and operator verification](DOCUMENT_INTELLIGENCE.md)

## Schema evolution

Migration 0008 extends existing deck, card and task records. Card UUIDs determine Anki note identity. A per-card modification stamp supports same-second edits and predictable reimports. Per-deck uniqueness rules and recorded review sequence numbers protect against duplicate inserts and repeated review submissions. The internal scheduler stores UTC due times and review history. Packages and delimited files are generated in memory on explicit download.

Task suggestions retain revision-specific evidence and the original date expression. A separate receipt records already imported evidence. Acceptance, completion and date confirmation are distinct fields. Calendar export validates the whole selection, uses stable task-derived UIDs and converts explicit local times through the saved timezone. Historical user-entered data remains readable after migration.

Non-secret workspace preferences are restored from SQLite during startup. Provider accounting joins existing Gemini attempt records with a local Ollama generation log. The usage display distinguishes measured transfers from local quota reservations. User-facing diagnostics expose allowlisted settings. [Feature and endpoint checklist](INTEGRATION_AUDIT.md)

Start from an empty database with `alembic upgrade head`. Version 0001 contains the frozen relational schema. Version 0002 installs FTS5 and its triggers. Migrations run on startup under a file lock and enable SQLite foreign keys, WAL and a busy timeout. Review generated migrations before commit, especially composite constraints and manually managed FTS objects. The storage tests exercise upgrade, downgrade, re-upgrade, source ownership and cascading index changes.
