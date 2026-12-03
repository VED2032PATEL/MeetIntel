import json
import os
from pathlib import Path
from types import SimpleNamespace

import pytest
from fastapi.testclient import TestClient
from pydantic import ValidationError
from sqlalchemy import func, select, text
from sqlalchemy.orm import Session

from app.core.config import Settings
from app.main import create_app
from app.models import (
    Artifact,
    Document,
    DocumentRevision,
    Element,
    Folder,
    Job,
    Page,
    PassageVector,
    Recording,
    Segment,
    TranscriptRevision,
)
from app.services.retrieval import assistant
from app.services.retrieval.encoder import Encoder, ready
from app.services.retrieval.index import encode_pending
from app.services.retrieval.search import Scope, Search, retrieve
from app.services.transcription.errors import TranscriptionError

BASE = "/api/knowledge"
HEAD = {"X-MeetIntel": "workspace"}


def fixture_sources(engine):
    with Session(engine) as db, db.begin():
        folder = Folder(name="Lecture")
        db.add(folder)
        db.flush()
        rec = Recording(title="A science lecture", folder_id=folder.id)
        db.add(rec)
        db.flush()
        rev = TranscriptRevision(recording_id=rec.id, number=1)
        db.add(rev)
        db.flush()
        seg = Segment(
            recording_id=rec.id,
            revision_id=rev.id,
            start_ms=750,
            end_ms=3600,
            text="Chlorophyll absorbs light during photosynthesis.",
        )
        db.add(seg)
        doc = Document(title="Plant slides", recording_id=rec.id, folder_id=folder.id)
        job = Job(kind="extract", state="completed", payload={})
        db.add_all([doc, job])
        db.flush()
        ver = DocumentRevision(
            document_id=doc.id, number=1, file_path="fixture", info={"job_id": job.id}
        )
        db.add(ver)
        db.flush()
        page = Page(document_id=doc.id, revision_id=ver.id, number=2, kind="slide")
        db.add(page)
        db.flush()
        el = Element(
            page_id=page.id,
            kind="paragraph",
            text="Photosynthesis uses sunlight. प्रकाश संश्लेषण पौधों में होता है।",
        )
        db.add(el)
        db.flush()
        return rec.id, doc.id, folder.id, seg.id, el.id


@pytest.mark.parametrize("fts", [True, False])
def test_keyword_scopes_and_current_revision(engine, settings, fts):
    rid, did, folder, _, _ = fixture_sources(engine)
    state = SimpleNamespace(engine=engine, settings=settings)

    def search(query, **options):
        return retrieve(state, Search(query=query, mode="keyword", **options))[
            "results"
        ]

    if not fts:
        with engine.begin() as conn:
            for event in ("insert", "update", "delete"):
                conn.exec_driver_sql("DROP TRIGGER IF EXISTS passage_" + event)
            conn.exec_driver_sql("DROP TABLE IF EXISTS passage_fts")
    rows = search("photosynthesis", scope=Scope(recordings=[rid], attached=True))
    assert {h["kind"] for h in rows} == {"document", "transcript"}
    assert search("chlorophyll", scope=Scope(documents=[did])) == []
    assert search("संश्लेषण", scope=Scope(folder_id=folder))[0]["page_number"] == 2
    assert search("chlorophyll", kinds=["transcript"])[0]["start_ms"] == 750
    assert search("lecture", kinds=["title"])[0]["recording_id"] == rid
    with Session(engine) as db, db.begin():
        rev = TranscriptRevision(recording_id=rid, number=2)
        db.add(rev)
        db.flush()
        db.add(
            Segment(
                recording_id=rid,
                revision_id=rev.id,
                start_ms=500,
                end_ms=3200,
                text="Corrected green pigment.",
            )
        )
        changed = rev.id
        db.delete(db.get(Document, did))
    assert not search("photosynthesis")
    assert search("pigment")[0]["revision_id"] == changed


@pytest.mark.skipif(
    os.getenv("MEETINTEL_REAL_EMBEDDINGS") != "1",
    reason="Requires pinned local MiniLM weights",
)
def test_multilingual_real_vectors_reindex_delete(engine, settings):
    rid, did, *_ = fixture_sources(engine)
    model_settings = Settings(_env_file=None)
    assert ready(model_settings)
    state = SimpleNamespace(engine=engine, settings=model_settings)
    encoder = Encoder(model_settings)
    for mode in ("semantic", "hybrid"):
        hits = retrieve(
            state,
            Search(
                query="How do plants use light?",
                mode=mode,
                kinds=["document", "transcript"],
                min_score=0.15,
            ),
            encoder,
            True,
        )["results"]
        assert hits
    req = Search(
        query="पौधों में प्रकाश संश्लेषण", mode="semantic", kinds=["document", "transcript"]
    )
    assert retrieve(state, req, encoder, True)["results"][0]["document_id"] == did
    with Session(engine) as db:
        count = db.scalar(select(func.count()).select_from(PassageVector))
        assert count >= 4
    encode_pending(state, encoder)
    with Session(engine) as db, db.begin():
        assert db.scalar(select(func.count()).select_from(PassageVector)) == count
        db.delete(db.get(Document, did))
    assert all(
        not h["document_id"] for h in retrieve(state, req, encoder, True)["results"]
    )
    with Session(engine) as db:
        assert db.scalar(select(func.count()).select_from(PassageVector)) < count


def test_artifact_updates_and_removed_source(engine, settings):
    rid, did, _, sid, eid = fixture_sources(engine)
    with Session(engine) as db, db.begin():
        rv = db.scalar(select(TranscriptRevision.id))
        dv = db.scalar(select(DocumentRevision.id))
        data = [
            dict(kind="notes", text="Botany handbook", cites=[f"T{sid}", f"D{eid}"])
        ]
        artifact = Artifact(
            kind="lecture",
            content=json.dumps(data),
            provider="ollama",
            model="test",
            cache_key="lecture-fixture",
            details={
                "refs": [["recording", rid, rv], ["document", did, dv]],
                "links": {
                    f"T{sid}": dict(
                        recording_id=rid, transcript_revision_id=rv, start_ms=750
                    )
                },
            },
        )
        db.add(artifact)
        db.flush()
        aid = artifact.id
    state = SimpleNamespace(engine=engine, settings=settings)

    def lookup(q, scope=Scope()):
        return retrieve(
            state, Search(query=q, mode="keyword", kinds=["notes"], scope=scope)
        )["results"]

    assert lookup("handbook")[0]["artifact_id"] == aid
    assert not lookup("handbook", Scope(recordings=[rid]))
    with Session(engine) as db, db.begin():
        data[0]["text"] = "Updated chloroplast glossary"
        db.get(Artifact, aid).content = json.dumps(data)
    assert lookup("glossary") and not lookup("handbook")
    with Session(engine) as db, db.begin():
        db.delete(db.get(Document, did))
    assert not lookup("glossary")


def node(key, parent=None):
    return dict(id=key, parent=parent, label=key, description="Evidence", cites=["T1"])


@pytest.mark.parametrize(
    "nodes,edges",
    [
        ([node("r"), node("r", "r")], []),
        ([node("r"), node("a", "b"), node("b", "a")], []),
        ([node("r"), node("a", "missing")], []),
        ([node("r")], [dict(origin="r", target="ghost", label="related")]),
    ],
)
def test_invalid_graph(nodes, edges):
    with pytest.raises(ValidationError):
        assistant.Graph(topic="map", nodes=nodes, cross_links=edges)


def test_private_scope_and_verified_chat_and_map(settings, monkeypatch):
    settings.ai_provider = "automatic"
    settings.gemini_max_requests_per_day = 10
    settings.gemini_max_requests_per_minute = 2
    monkeypatch.setattr(assistant, "available_local", lambda s: True)
    called = []

    def provider(state, name, prompt, refs, consent, schema):
        assert name == "ollama"
        called.append(name)
        if schema is assistant.Graph:
            return (
                schema(
                    topic="Photosynthesis",
                    nodes=[dict(node("root"), cites=["T1", "D1"])],
                ),
                {},
            )
        return (
            schema(
                claims=[
                    dict(
                        text="Chlorophyll absorbs light.",
                        source="T1",
                        quote="Chlorophyll absorbs light",
                    )
                ]
            ),
            {},
        )

    monkeypatch.setattr(assistant, "call", provider)
    with TestClient(
        create_app(settings), base_url="http://localhost", headers=HEAD
    ) as c:
        rid, did, *_ = fixture_sources(c.app.state.engine)
        scope = dict(recordings=[rid], documents=[did])
        with Session(c.app.state.engine) as db, db.begin():
            db.get(Recording, rid).media_metadata = {"local_only": False}
        cid = c.post(BASE + "/chats", json={"scope": scope}).json()["id"]
        path = BASE + f"/chats/{cid}"
        opts = dict(
            question="photosynthesis",
            mode="keyword",
            consent_text=True,
            consent_documents=True,
        )
        reply = c.post(path + "/ask", json=opts).json()
        assert reply["citations"][0]["start_ms"] == 750
        assert "restricted" in reply["fallback_reason"]
        absent = c.post(
            path + "/ask", json=dict(opts, question="Volcanic rock?")
        ).json()
        assert absent["insufficient"] and not absent["citations"]
        assert len(c.get(path).json()["messages"]) == 4
        res = c.post(
            BASE + "/maps",
            json=dict(scope=scope, consent_text=True, consent_documents=True),
        )
        assert res.status_code == 201, res.text
        m = res.json()
        assert m["provider"] == "ollama" and {h["kind"] for h in m["citations"]} == {
            "transcript",
            "document",
        }
        target = BASE + f"/maps/{m['id']}"
        edit = dict(node="root", previous="root", label="Revised label")
        assert c.patch(target, json=edit).is_success
        assert c.patch(target, json=edit).status_code == 409
        assert c.get(target).json()["nodes"][0]["label"] == "Revised label"
        assert called == ["ollama", "ollama"]
        with Session(c.app.state.engine) as db, db.begin():
            db.delete(db.get(Document, did))
        with Session(c.app.state.engine) as db, db.begin():
            replacement = Document(title="Unrelated material")
            db.add(replacement)
            db.flush()
            assert replacement.id != did
        assert c.get(target).json()["outdated"]
        assert c.post(path + "/ask", json=opts).status_code == 422
        assert c.delete(target).status_code == 204
        assert c.get(target).status_code == 404
        assert c.delete(path).status_code == 204 and c.get(path).status_code == 404


@pytest.mark.parametrize(
    "source,quote", [("D999", "excerpt"), ("D1", "words that were never spoken")]
)
def test_reject_unsupported_claim(monkeypatch, source, quote):
    value = assistant.Answer(
        claims=[dict(text="An answer", source=source, quote=quote)]
    )
    monkeypatch.setattr(
        assistant,
        "generate",
        lambda *a: (value, "ollama", "test", None, {"D1": "Genuine excerpt"}),
    )
    with pytest.raises(TranscriptionError, match="source verification"):
        assistant.answer(
            None, Scope(), assistant.Permissions(), "Question", [{"id": "D1"}]
        )
