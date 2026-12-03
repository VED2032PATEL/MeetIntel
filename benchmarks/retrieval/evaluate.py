"""Measure production retrieval over a disposable SQLite library with a warm local encoder."""

import argparse, json, sys, tempfile
from pathlib import Path
from statistics import mean
from time import perf_counter
from types import SimpleNamespace

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "backend"))
from sqlalchemy.orm import Session
from app.core.config import Settings
from app.core.database import connect, migrate
from app.models import (
    Recording,
    Segment,
    TranscriptRevision,
    Document,
    DocumentRevision,
    Page,
    Element,
    Job,
)
from app.services.retrieval.encoder import Encoder, VERSION
from app.services.retrieval.index import encode_pending
from app.services.retrieval.search import Search, retrieve


def populate(db, sources):
    names = {}
    for s in sources:
        if s["kind"] == "transcript":
            r = Recording(title=s["title"], duration_ms=s["end_ms"])
            db.add(r)
            db.flush()
            v = TranscriptRevision(recording_id=r.id, number=1)
            db.add(v)
            db.flush()
            p = Segment(
                recording_id=r.id,
                revision_id=v.id,
                text=s["text"],
                start_ms=s["start_ms"],
                end_ms=s["end_ms"],
            )
            db.add(p)
            db.flush()
            names["T" + str(p.id)] = s["name"]
        else:
            d = Document(title=s["title"])
            db.add(d)
            db.flush()
            j = Job(kind="extract", state="completed", payload={})
            db.add(j)
            db.flush()
            v = DocumentRevision(
                document_id=d.id, number=1, file_path="benchmark", info={"job_id": j.id}
            )
            db.add(v)
            db.flush()
            page = Page(document_id=d.id, revision_id=v.id, number=1, kind="page")
            db.add(page)
            db.flush()
            el = Element(page_id=page.id, kind="paragraph", text=s["text"])
            db.add(el)
            db.flush()
            names["D" + str(el.id)] = s["name"]
    return names


def evaluate(k):
    data = json.loads(
        Path(__file__).with_name("corpus.json").read_text(encoding="utf-8")
    )
    settings = Settings()
    encoder = Encoder(settings)
    with tempfile.TemporaryDirectory() as tmp:
        engine = connect(
            Settings(
                _env_file=None,
                database_url="sqlite:///" + str(Path(tmp) / "eval.db"),
                data_dir=tmp,
            )
        )
        try:
            migrate(engine)
            state = SimpleNamespace(engine=engine, settings=settings)
            with Session(engine) as db, db.begin():
                names = populate(db, data["sources"])
            encode_pending(state, encoder)
            scores = {}
            for mode in ("keyword", "semantic", "hybrid"):
                rows = []
                for case in data["queries"]:
                    req = Search(
                        query=case["q"],
                        mode=mode,
                        top_k=k,
                        kinds=["document", "transcript"],
                        min_score=0.35,
                    )
                    start = perf_counter()
                    found = [
                        names[h["id"]]
                        for h in retrieve(state, req, encoder, True)["results"]
                    ]
                    ms = (perf_counter() - start) * 1000
                    started = perf_counter()
                    full = retrieve(state, req, locked=True)["results"]
                    end_to_end = (perf_counter() - started) * 1000
                    assert [names[h["id"]] for h in full] == found
                    expected = set(case["relevant"])
                    n = len(expected.intersection(found))
                    rows.append(
                        dict(
                            query=case["q"],
                            judgment=case["judgment"],
                            found=found,
                            latency_ms=round(ms, 2),
                            request_ms=round(end_to_end, 2),
                            precision=n / k if expected else None,
                            recall=n / len(expected) if expected else None,
                            rr=(
                                next(
                                    (
                                        1 / i
                                        for i, v in enumerate(found, 1)
                                        if v in expected
                                    ),
                                    0,
                                )
                                if expected
                                else None
                            ),
                            abstained=(not found) if not expected else None,
                        )
                    )
                published = [r for r in rows if r["judgment"] == "published-human"]
                scores[mode] = dict(
                    queries=rows,
                    published_annotations={
                        metric: round(mean(r[metric] for r in published), 4)
                        for metric in ("precision", "recall", "rr")
                    },
                    **{
                        col: round(mean(r[col] for r in rows if r[col] is not None), 4)
                        for col in (
                            "precision",
                            "recall",
                            "rr",
                            "latency_ms",
                            "request_ms",
                        )
                    }
                )
            return dict(k=k, model=VERSION, minimum=0.35, modes=scores)
        finally:
            engine.dispose()


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("--k", type=int, default=2)
    p.add_argument("--output", type=Path)
    a = p.parse_args()
    result = json.dumps(evaluate(a.k), ensure_ascii=False, indent=2)
    if a.output:
        a.output.write_text(result + "\n", encoding="utf-8")
    else:
        print(result)
