# Feature matrix

| Approved capability | Implementation through Phase 3 | User-facing availability |
| --- | --- | --- |
| Local workspace and offline operation | FastAPI, Vite, Windows scripts, local storage, connectivity and health | Dashboard, diagnostics and all ten routes |
| Processing control | Persistent FIFO jobs, progress, cancellation, bounded retry, restart recovery and exclusive local workload lock | Database check, job history and eligible actions |
| Privacy and hybrid routing | Offline, online and automatic policy, free-tier confirmation, independent data consents and local usage reservations | Runtime configuration and persisted consent controls in Settings |
| Recording management and organization | Streamed imports, normalized media, folders, tags, favourites and recording-owned rows | Rename, organize, delete, filter and sort in Recordings. Privacy filters display recorded cloud authorization. |
| Batch ASR in English, Hindi and Hinglish | Multilingual Whisper with VAD and word times. Dedicated Gemini verbatim transcription with chunk reconciliation, quota reservations and scoped consent. | Local, Cloud and Automatic selections. Real English CPU inference verified. Gemini service access and Hindi/Hinglish quality remain unverified. |
| Live microphone transcription | MediaRecorder drafts, PCM worklet, sequenced WebSocket frames, local CPU Whisper and consent-gated Gemini Live | Record, pause, resume, preview and save. Real local captions and browser recovery verified. Google service access requires an opt-in smoke. |
| Diarization and synchronized playback | Optional offline Community-1 pipeline, interval alignment, overlapping activity and reuse of batch cloud labels | Speaker activity, renaming, timing and playback controls. Community-1 inference requires gated weights and a separate environment. |
| Editable transcripts and history | Immutable revisions with optimistic concurrency, segment edits and word-alignment invalidation | Search and highlight, edit, save, discard and browse earlier revisions. Download SRT, WebVTT or timestamped TXT. |
| PDF/PPTX, slides and OCR | Documents, revisions, pages, slides, elements and extraction protocol | Read-only document library. Import, Docling OCR and PowerPoint extraction are planned. |
| Gemini and Ollama generation | Optional real adapters and guarded routing | Maintainer probes. Notes, summaries, definitions and chapter workflows are planned. |
| Decisions, action items and deadlines | Generated artifact, action item, task and calendar schema | Extraction and task management UI are planned. |
| Quizzes, flashcards, mind maps and Anki | Artifact citations, decks, cards and Mermaid source storage | Study workflows, rendering and export are planned. |
| Semantic and hybrid search | FTS5 maintenance, vector storage, source identities and embedding protocol | MiniLM encoding, NumPy scoring, ranking and search UI are planned. |
| Grounded question answering | Conversation, message and multi-source artifact citation schema | Retrieval and answer generation are planned. |
| Calendar, task integration and downloadable formats | Task/event persistence and export module boundaries | ICS, Anki, PDF and other downloads are planned. |
| Genuine evaluation and analytics | Usage reservations and evaluation result schema | Benchmark datasets, measurements and analytics UI are planned. |

Future-feature routes identify their development status. Empty library counts come from SQLite. A backend outage produces a connection error and removes unavailable data from the screen.
