# Feature matrix

| Approved capability | Implementation through Phase 5 | User-facing availability |
| --- | --- | --- |
| Local workspace and offline operation | FastAPI, Vite, Windows scripts, local storage, connectivity and health | Dashboard, diagnostics and all ten routes |
| Processing control | Persistent FIFO jobs, progress, cancellation, bounded retry, restart recovery and exclusive local workload lock | Database check, job history and eligible actions |
| Privacy and hybrid routing | Offline, online and automatic policy, free-tier confirmation, independent data consents and local usage reservations | Runtime configuration and persisted consent controls in Settings |
| Recording management and organization | Streamed imports, normalized media, folders, tags, favourites and recording-owned rows | Rename, organize, delete, filter and sort in Recordings. Privacy filters display recorded cloud authorization. |
| Batch ASR in English, Hindi and Hinglish | Multilingual Whisper with VAD and word times. Dedicated Gemini verbatim transcription with chunk reconciliation, quota reservations and scoped consent. | Local, Cloud and Automatic selections. Real English CPU inference verified. Gemini service access and Hindi/Hinglish quality remain unverified. |
| Live microphone transcription | MediaRecorder drafts, PCM worklet, sequenced WebSocket frames, local CPU Whisper and consent-gated Gemini Live | Record, pause, resume, preview and save. Real local captions and browser recovery verified. Google service access requires an opt-in smoke. |
| Diarization and synchronized playback | Optional offline Community-1 pipeline, interval alignment, overlapping activity and reuse of batch cloud labels | Speaker activity, renaming, timing and playback controls. Community-1 inference requires gated weights and a separate environment. |
| Editable transcripts and history | Immutable revisions with optimistic concurrency, segment edits and word-alignment invalidation | Search and highlight, edit, save, discard and browse earlier revisions. Download SRT, WebVTT or timestamped TXT. |
| Document intelligence | Revisioned PDF, PPTX, DOCX, TXT and Markdown extraction; local OCR and optional Docling | Import, attach, detach, preview, revise and delete materials. Page-to-transcript estimates support manual corrections. |
| Gemini and Ollama generation | Structured generation, citation validation, chunk checkpoints, revision-aware caching and extractive fallback | Source selection, English/Hindi generation, artifact history, editing, provider checks and local accounting. Actual service availability depends on configuration. |
| Decisions, action items and deadlines | Evidence-grounded meeting artifacts and reviewable deadline phrases | Review decisions, suggestions, owners and action items. Calendar integration remains planned. |
| Quizzes, flashcards and Anki | Cited assessments and flashcard generation | Score quizzes, read explanations and reveal flashcards. Anki export remains planned. |
| Mind maps | Structured provider output, validated trees and cross-links, revision-aware storage, bundled Mermaid | Generate, inspect sources, edit labels, collapse, pan, zoom, regenerate and export SVG or PNG. Offline source outlines are labelled. |
| Keyword, semantic and hybrid search | English/Hindi FTS5 and Unicode fallback, pinned CPU MiniLM, persisted vectors, NumPy cosine scoring and reciprocal rank fusion | Scope by recording, document, attachment, folder or library. Follow citations and rebuild the index. |
| Grounded question answering | Local retrieval, source-specific privacy checks, structured claims and verified supporting excerpts | Ask questions, revisit or delete conversations, inspect citations and see the actual provider or evidence-only fallback. |
| Calendar, task integration and downloadable formats | Task/event persistence and export module boundaries | ICS, Anki, PDF and other downloads are planned. |
| Genuine evaluation and analytics | Provider accounting and reproducible local retrieval benchmark | Inspect precision, recall, MRR, latency and per-query results for all three modes. The broader analytics dashboard remains planned. |

Future-feature routes identify their development status. Empty library counts come from SQLite. A backend outage produces a connection error and removes unavailable data from the screen.
