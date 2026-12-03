# Small multisource retrieval benchmark

Run the evaluator from the repository root with the optional local model installed. It builds a disposable SQLite library, runs the production passage synchronizer and all three ranking modes, and removes the database afterward. No user material or generative provider participates.

```powershell
.\.venv\Scripts\python.exe scripts/download_embeddings.py
.\.venv\Scripts\python.exe benchmarks/retrieval/evaluate.py --k 2 --output benchmarks/retrieval/results.json
```

## Evidence and relevance labels

The corpus contains five sources and eight queries. Three queries preserve published human annotations. Five project-authored relevance sets cover audio, documents, combined evidence, Hindi search and a question without evidence. Their provenance is recorded separately in the JSON. Independent human review of the five project-authored sets is pending.

- **Speech** is an actual local Faster Whisper base transcription of the public JFK excerpt used by the project's checksum-verified speech smoke. The segment covers the eleven-second clip. [OpenAI Whisper test fixture](https://github.com/openai/whisper/blob/main/tests/jfk.flac)
- **Archive** is a short project-written factual document giving the date and location of Kennedy's inaugural address. **Guide** is original Hindi operator guidance about MeetIntel's local search. [JFK Library address and date](https://www.jfklibrary.org/learn/about-jfk/historic-speeches/inaugural-address)
- **Olympics** contains the answer-bearing Hindi Wikipedia sentence from MLQA's development release. The Hindi and English queries retain the published question and human answer span for ID `08cc31119c46d3089fb31d4d5fc1fade5ebc1c63` in `dev-context-hi-question-{hi,en}.json`. The paragraph was shortened to that sentence. The excerpt and queries remain licensed under CC BY-SA 3.0. Attribution belongs to the contributing Wikipedia editors and Patrick Lewis, Barlas Oğuz, Ruty Rinott, Sebastian Riedel and Holger Schwenk. [MLQA dataset and release](https://github.com/facebookresearch/MLQA) · [License](https://creativecommons.org/licenses/by-sa/3.0/)
- **Committee** reproduces Welsh committee transcript turns 102–103 and their original speaker labels, joined as a text document. QMSum annotators selected those turns for specific query 9 of validation meeting 1, both zero-based indices. The release supplies turn indices without recording times. The question and span use the repository's MIT-licensed release. [QMSum validation source](https://github.com/Yale-LILY/QMSum/blob/83d7768c1f2b4dfeb091385d3dc7e239b8e5bb7e/data/Committee/jsonl/val.jsonl) · [QMSum conventions and authorship](https://github.com/Yale-LILY/QMSum)

## Observed Windows CPU run

| Retrieval mode | Precision@2 | Recall@2 | MRR | Mean warm retrieval | Mean request including model load |
| --- | ---: | ---: | ---: | ---: | ---: |
| Keyword | 0.429 | 0.714 | 0.714 | 3.0 ms | 2.3 ms |
| Semantic | 0.500 | 0.929 | 1.000 | 19.5 ms | 1,611 ms |
| Hybrid | 0.571 | 1.000 | 1.000 | 17.4 ms | 1,380 ms |

All three modes returned zero results for the volcano question at the specified threshold. On the three published human judgments alone, keyword recall@2 was 0.333, semantic recall@2 was 1.000 and hybrid recall@2 was 1.000. The recorded per-query results show which sources each mode returned. [Observed results](results.json)

## Interpreting results

Every mode receives identical queries, source filters, K and minimum relevance (0.35). Precision@K uses K as its denominator even if fewer passages are returned. Recall uses the size of the labelled relevant set. MRR uses the first relevant rank. Metrics average the seven answerable queries. The eighth query records abstention separately. Mean latency includes all eight queries. Each query is measured with an already-loaded encoder (`latency_ms`) and via normal retrieval including per-request encoder initialization (`request_ms`). Both timings exclude corpus construction, background queuing, HTTP and browser rendering. The evaluator verifies the two runs return the same ranking. The JSON preserves the model revision, returned sources and per-query measurements.

The results also report precision, recall and reciprocal rank separately for the three published human annotations under `published_annotations`. This fixture exercises behavior and regressions. Eight queries do not establish accuracy on a user's library.
