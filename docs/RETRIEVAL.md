# Search, assistant and mind maps

## Use the local index

Search covers recording and document titles, tags, the current transcript, completed document extraction and current cited summaries, notes, concepts, definitions and chapters. Choose a retrieval mode, scope and optional source type. Multiple selections form a union. A folder further restricts that union. **Include documents attached to selected recordings** expands the recording selection. Study artifacts with several source owners require all their owners to be inside the scope.

Keyword retrieval uses SQLite FTS5/BM25 when the installed SQLite includes FTS5. The fallback scans Unicode letters, marks and numbers with case folding. Semantic retrieval uses the pinned Sentence Transformers model and its published 8-bit ONNX weights on CPU. The encoder takes up to 126 content tokens per window, with up to 16 overlapping tokens, processes eight windows at a time, then mean-pools and normalizes 384-dimensional vectors. SQLite stores the offsets and vectors. Hybrid retrieval adds reciprocal ranks with a constant of 60. Relevance filtering uses term coverage and cosine similarity. Ranking and the displayed relevance value measure different properties.

After the normal setup, run the model download once. Credentials are optional for the application and the public model download uses no token. The download targets the configured data directory. Model inference, search and reindexing run locally. Hybrid search displays a keyword fallback notice when the weights or runtime dependencies are missing. Semantic-only requests explain which model is needed.

```powershell
.\.venv\Scripts\python.exe scripts/download_embeddings.py
```

The worker notices changed sources during idle checks. Search also reconciles changes before returning results. A first semantic search may wait for pending vectors or an active local workload. Open **Search → Local index** to inspect coverage, rebuild progress or an error. The manual rebuild rewrites embeddings from current material. Restarted indexing can reuse completed passage vectors with matching fingerprints and the current encoder version. The application loads the encoder for the workload and can release it afterward. [Upstream model and published weights](https://huggingface.co/sentence-transformers/paraphrase-multilingual-MiniLM-L12-v2/tree/e8f8c211226b894fcb81acc59f3b34ba3efd5f42)

## Ask about selected materials

Open **Assistant**, choose a scope and ask a question. Each conversation retains its scope and history. Opening a saved conversation restores them. A scope change begins a fresh conversation. Follow-up questions with references to the preceding question can reuse it for local retrieval. The generation provider receives the current question and bounded source excerpts. The answer includes verified verbatim supporting quotations. Open each evidence entry to inspect the original timestamp or document page. Check the excerpt when interpreting a generated claim.

The policy checks every selected owner before sending text to Google, including owners whose passages did not rank highly. Online operation also requires the existing free-tier settings and request budgets, persistent data-type permissions, source eligibility and per-request consent. Private material can be processed by local Ollama in Automatic mode. When generation is unavailable, the workspace labels retrieved excerpts as evidence. Empty retrieval and empty model claims produce an insufficient-evidence response. No web search participates in answering.

## Build a map

Choose **Mind Maps** under Search or Study Tools, select the material and generate a map. A generated chapter in Study Tools also provides **Map this chapter**. Whole-material maps sample up to twelve passages across up to ten owners and show the sample size. Chapter maps use their cited passage set. A scope containing unprocessed material prompts you to finish extraction or narrow the selection.

Ollama or Gemini supplies structured graph data with source IDs. The server checks node IDs, parent pointers, one root, maximum depth six, bounded labels, up to 36 nodes and 24 cross-links, and source coverage. In the absence of a generation provider, a deterministic source outline uses genuine source excerpts and displays its provenance. Select a topic in the diagram or outline, inspect its description, follow a citation or edit its label. Collapse branches through the outline. Drag a zoomed drawing to pan. SVG and PNG export the currently visible branches. The accessible outline remains available if diagram rendering fails.

Maps retain revision references and expose outdated status after a source changes. Regeneration creates a new saved map. Deleting a conversation or map removes it from the workspace. Source excerpts saved in other conversations or maps are independent historical records and can be removed by deleting those records.

## Verify

```powershell
$env:MEETINTEL_REAL_EMBEDDINGS='1'
$env:MEETINTEL_REAL_ASR='1'
.\scripts\test.ps1 -Browser
.\.venv\Scripts\python.exe benchmarks/retrieval/evaluate.py --k 2
```

With the application running and the matching generation provider configured, the following commands verify a real cited answer and graph on a small non-sensitive water-science note. The smoke checks the actual provider name and cleans up its document, conversation and map. Run the Google command only when you authorize sending that note and question to the configured free-tier project.

```powershell
.\.venv\Scripts\python.exe scripts/smoke_study.py --knowledge --provider ollama
.\.venv\Scripts\python.exe scripts/smoke_study.py --knowledge --provider gemini --authorize-google
```

Provider checks and credential setup follow the [existing generation guide](DOCUMENT_INTELLIGENCE.md). Benchmark labels, licensing and measurement details are in the [benchmark notes](../benchmarks/retrieval/README.md).
