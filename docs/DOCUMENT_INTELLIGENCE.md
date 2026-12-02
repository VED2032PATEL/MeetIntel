# Document and study workspaces

## Import and read

Start the Phase 4 backend after running setup. In **Documents**, select one or more PDFs, PPTX slides, DOCX documents, UTF-8 TXT or Markdown files. Choose a recording or leave **Document only** selected. Importing a new revision keeps previous pages and citation targets. Use the attachment selector to attach or detach existing materials. Opening a document shows the extracted reading order and page warnings. PDF pages and PPTX slides use their original numbering. DOCX, Markdown and TXT use logical pages of approximately 6,000 characters.

The lightweight CPU extractor uses PyMuPDF for PDF text, font-based heading estimates and geometric tables. It reads Office packages through bounded ZIP access and entity-safe XML parsing. PPTX extraction follows presentation relationships and includes accessible text, tables and notes. Images and diagrams can contain additional information. Preview shows extracted text and warnings. Convert legacy PPT to PPTX before import. Encrypted documents, active embedded binaries, unsafe archive paths and excessive archive expansion are rejected. Office hyperlinks are inert in the text viewer.

The default file-size cap is controlled by `MAX_DOCUMENT_SIZE_MB`. Extraction rejects oversized results explicitly. Document deletion removes its local files, pages and elements. Already generated study materials stay in the local artifact history and show an outdated notice when sources are revised or deleted.

## Optional OCR and structured layout

Select **OCR scanned PDFs** to recognize raster pages that lack extractable text. The lightweight path uses local Tesseract language data through PyMuPDF. Put the fast English language file in `data/models/tessdata` and add Hindi for bilingual recognition. Use the corresponding folder under a custom DATA_DIR. The repository excludes downloaded weights. From PowerShell at the project root:

```powershell
$folder = New-Item -ItemType Directory -Force data/models/tessdata
$base = "https://raw.githubusercontent.com/tesseract-ocr/tessdata_fast/87416418657359cb625c412a48b6e1d6d41c29bd"
foreach ($language in @("eng", "hin")) {
    Invoke-WebRequest "$base/$language.traineddata" -OutFile (Join-Path $folder "$language.traineddata")
}
```

For table-heavy PDFs, the optional Docling path processes one page per conversion on CPU and uses a separate Python environment. Provision the offline layout, table and OCR models explicitly:

```powershell
.\.venv\Scripts\python.exe -m venv .venv-docling
.\.venv-docling\Scripts\python.exe -m pip install "docling==2.64.1"
.\.venv-docling\Scripts\docling-tools.exe models download -o data/models/docling layout tableformer rapidocr
```

Select **Docling PDF** for that import. If startup fails, MeetIntel uses lightweight extraction and records a warning. A mid-document failure leaves the job failed and its partial results unavailable to generation. The optional environment and assets are separate from the core install. [Docling model downloader](https://github.com/docling-project/docling/blob/v2.64.1/docling/cli/models.py) · [Offline OCR language data](https://github.com/tesseract-ocr/tessdata_fast)

## Generate and review

In **Study tools**, select a recording, one or more documents, or both. Choose Lecture, Meeting or General and English or Hindi. **Generate study material** uses the configured AI mode. A matching artifact can be reused locally. **Regenerate selection** requests a fresh result. Saved artifacts show the actual provider, model, fallback reason, elapsed time, source links and revision status. Quiz answers are scored locally. Flashcards reveal their answers on demand.

- **Offline** uses the loopback Ollama service and its installed `qwen3:1.7b` model. Check with `ollama list`. If you choose to install that model, run `ollama pull qwen3:1.7b`. Requests use a bounded context, structured JSON, disabled thinking and unload after completion.
- **Online** uses the allowlisted Gemini Flash-Lite model when the free-tier project, key, request budgets and permissions are configured. Set the applicable `ALLOW_CLOUD_TEXT` and/or `ALLOW_CLOUD_DOCUMENTS` flags and grant those scopes in Settings. Clear **local only** for every selected source that may leave the machine. Confirm each content type for this generation. Only selected extracted text, scoped identifiers and task instructions are transmitted. An attachment does not transfer permission from its parent recording.
- **Automatic** checks the same cloud restrictions before each Google attempt. A restricted selection or unavailable service can run locally. Provider rejection or invalid output surfaces as a failure. When the eligible engines are unavailable, deterministic extraction supplies source-language passages, frequent keywords, topic suggestions and statistics. Translation, model-written notes and assessments require a generative model.

Use **Test connection** in the provider controls for an explicit availability check. Gemini tests query model metadata and consume a local request reservation. Settings shows locally observed usage. Billing, eligibility and official quotas are controlled by Google. [Gemini structured output](https://ai.google.dev/gemini-api/docs/structured-output) · [Free-tier terms](https://ai.google.dev/gemini-api/docs/pricing) · [Ollama generation](https://docs.ollama.com/api/generate)

Citation links open the recording time or an immutable document revision and page. Short exact quotes must match a cited passage. Meeting commitments require verbatim evidence; ambiguous commitment wording is treated as a suggestion. Owners and deadline phrases must appear in that evidence. Dates are retained as written with normalization unset. Review before scheduling. An edit is identified as manual and removed from reusable generation-cache entries. Citation validation establishes provenance; readers should still check whether a model's paraphrase supports its conclusion.

## Estimated slide associations

Open a page of an attached document to see a word-similarity estimate when transcript text overlaps. To correct it, select the actual passage and save the association. **Estimate with local MiniLM** optionally uses the locally cached multilingual sentence encoder. Both automated methods are estimates. To provision the optional encoder:

```powershell
.\.venv\Scripts\python.exe -m venv .venv-embeddings
.\.venv-embeddings\Scripts\python.exe -m pip install "sentence-transformers==5.1.2"
.\.venv-embeddings\Scripts\python.exe -c "from huggingface_hub import snapshot_download; snapshot_download('sentence-transformers/paraphrase-multilingual-MiniLM-L12-v2', local_dir='data/models/multilingual-MiniLM')"
```

## Real provider verification

With MeetIntel running, each command imports a fixed non-sensitive paragraph, runs actual generation, checks the actual provider and citations, and deletes the smoke document. The resulting artifact remains visible as outdated.

```powershell
# Offline mode with Ollama running and qwen3:1.7b installed
.\.venv\Scripts\python.exe scripts/smoke_study.py --provider ollama

# Eligible free-tier project, online mode, document permission and request budgets
.\.venv\Scripts\python.exe scripts/smoke_study.py --provider gemini --authorize-google
```

The second command explicitly authorizes sending the fixed public sample to Google. Keep credentials in the protected backend environment. The free-tier switch enforces application policy and does not change external billing.
