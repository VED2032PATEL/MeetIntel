# Third-party notices

The optional speech verification command downloads the pinned JFK inaugural-address excerpt used by OpenAI Whisper into ignored local storage. The fixture is identified by its SHA-256 checksum and is not distributed in this repository. [Upstream test fixture](https://github.com/openai/whisper/blob/6e3be77e1a105e59086e3e21ff5f609fd6fa89a5/tests/jfk.flac) · [Speech provenance](https://www.archives.gov/milestone-documents/president-john-f-kennedys-inaugural-address)

MeetIntel references upstream packages through its package managers. The exact dependency graphs are in the Python requirements locks and the frontend npm lockfile. Installed distributions include their own license files and applicable notices. Preserve those notices when distributing packages or compiled bundles.

| Component | Upstream project |
| --- | --- |
| API and runtime | [FastAPI](https://github.com/fastapi/fastapi), [Starlette](https://github.com/encode/starlette), [Uvicorn](https://github.com/encode/uvicorn), [Pydantic Settings](https://github.com/pydantic/pydantic-settings), [HTTPX](https://github.com/encode/httpx) |
| Storage and resource ownership | [SQLite and FTS5](https://sqlite.org/fts5.html), [SQLAlchemy](https://github.com/sqlalchemy/sqlalchemy), [Alembic](https://github.com/sqlalchemy/alembic), [filelock](https://github.com/tox-dev/filelock) |
| Web application | [React](https://github.com/facebook/react), [React Router](https://github.com/remix-run/react-router), [Vite](https://github.com/vitejs/vite), [TypeScript](https://github.com/microsoft/TypeScript), [Tailwind CSS](https://github.com/tailwindlabs/tailwindcss), [Lucide](https://github.com/lucide-icons/lucide) |
| Verification | [Pytest](https://github.com/pytest-dev/pytest), [Vitest](https://github.com/vitest-dev/vitest), [Playwright](https://github.com/microsoft/playwright) |
| Optional AI packages | [Faster Whisper](https://github.com/SYSTRAN/faster-whisper), [CTranslate2](https://github.com/OpenNMT/CTranslate2), [PyAV](https://github.com/PyAV-Org/PyAV), [Google Gen AI Python SDK](https://github.com/googleapis/python-genai) |
| Optional local runtime and model | [Ollama](https://github.com/ollama/ollama), [Qwen3 1.7B model information](https://ollama.com/library/qwen3:1.7b) |

Model weights and runtime binaries are installed separately and carry their own terms. MeetIntel does not distribute model weights.

Optional local speaker analysis uses [pyannote.audio](https://github.com/pyannote/pyannote-audio) and separately downloaded [Community-1 weights](https://huggingface.co/pyannote/speaker-diarization-community-1). WebSocket transport uses [websockets](https://github.com/python-websockets/websockets).

Phase 4 uses PyMuPDF under its open-source AGPL licensing option and defusedxml for entity-safe Office XML parsing. Optional isolated integrations use Docling and Sentence Transformers. OCR data and MiniLM weights are installed separately under their respective model terms. [PyMuPDF licensing](https://pymupdf.readthedocs.io/en/latest/about.html#license) · [defusedxml](https://github.com/tiran/defusedxml) · [Docling](https://github.com/docling-project/docling) · [Sentence Transformers](https://github.com/UKPLab/sentence-transformers) · [Tesseract language data](https://github.com/tesseract-ocr/tessdata_fast)

Phase 5 bundles Mermaid.js (MIT) through npm. The optional CPU retrieval download uses the upstream multilingual MiniLM model (Apache-2.0), the published AVX2 quantization and tokenizer. The ONNX Runtime, Tokenizers and NumPy versions are pinned in the local AI requirements lock. [Mermaid](https://github.com/mermaid-js/mermaid) · [MiniLM model card](https://huggingface.co/sentence-transformers/paraphrase-multilingual-MiniLM-L12-v2)

The benchmark credits the public speech excerpt, MLQA/Wikipedia (CC BY-SA 3.0) and QMSum (MIT) with source IDs and modifications in its [dataset notes](benchmarks/retrieval/README.md).

Phase 6 generates local Anki packages with genanki (MIT) and calendar files with icalendar (BSD-2-Clause). The optional compatibility check uses the official Anki collection engine in a separate environment. [genanki](https://github.com/kerrickstaley/genanki) · [icalendar](https://github.com/collective/icalendar) · [Anki](https://github.com/ankitects/anki)
