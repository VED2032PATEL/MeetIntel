import io
import json
import time
from zipfile import ZipFile
from types import SimpleNamespace
import pymupdf
import pytest
from fastapi.testclient import TestClient
from sqlalchemy.orm import Session
from app.main import create_app
from app.models import Recording, TranscriptRevision, Segment, Document, Permission
from app.services.ai import study
from app.services.ai.policy import PolicyDenied, BudgetExceeded
from app.services.documents.extract import extract, inspect, InvalidDocument
from app.services.transcription.errors import TranscriptionError

HEAD = {"X-MeetIntel": "workspace"}


@pytest.fixture
def client(settings):
    with TestClient(create_app(settings), base_url="http://localhost") as c:
        yield c


def pdf(blank=False, encrypted=False):
    with pymupdf.open() as d:
        page = d.new_page()
        if not blank:
            page.insert_text((40, 40), "Lecture material explains angular momentum.")
        return d.tobytes(
            encryption=pymupdf.PDF_ENCRYPT_AES_256
            if encrypted
            else pymupdf.PDF_ENCRYPT_NONE,
            user_pw="private",
        )


def package(parts):
    buf = io.BytesIO()
    with ZipFile(buf, "w") as z:
        ppt = "ppt/presentation.xml" in parts
        main = "ppt/presentation.xml" if ppt else "word/document.xml"
        mime = "presentationml.presentation" if ppt else "wordprocessingml.document"
        z.writestr(
            "[Content_Types].xml",
            f'<Types><Override PartName="/{main}" ContentType="application/vnd.openxmlformats-officedocument.{mime}.main+xml"/></Types>',
        )
        for k, v in parts.items():
            z.writestr(k, v)
    return buf.getvalue()


def test_pdf_text_scans_and_encryption(tmp_path):
    f = tmp_path / "a.pdf"
    f.write_bytes(pdf())
    inspect(f, "pdf")
    assert "angular momentum" in list(extract(f, "pdf"))[0][2][0][1]
    f.write_bytes(pdf(blank=True))
    assert "require OCR" in list(extract(f, "pdf"))[0][3][-1]
    f.write_bytes(pdf(encrypted=True))
    with pytest.raises(InvalidDocument):
        inspect(f, "pdf")


def test_office_order_notes_tables_and_archive_rules(tmp_path):
    parts = {
        "ppt/presentation.xml": '<p xmlns:r="urn:r"><sldId r:id="k"/></p>',
        "ppt/_rels/presentation.xml.rels": '<Relationships><Relationship Id="k" Type="x/slide" Target="slides/slide7.xml"/></Relationships>',
        "ppt/slides/slide7.xml": "<sld><sp><ph type='title'/><p><t>Momentum</t></p></sp><tbl><tr><tc><p><t>Mass</t></p></tc></tr></tbl><pic/></sld>",
        "ppt/slides/_rels/slide7.xml.rels": '<Relationships><Relationship Id="n" Type="x/notesSlide" Target="../notesSlides/notesSlide1.xml"/></Relationships>',
        "ppt/notesSlides/notesSlide1.xml": "<notes><p><t>Explain inertia</t></p></notes>",
    }
    path = tmp_path / "lecture.pptx"
    path.write_bytes(package(parts))
    inspect(path, "pptx")
    page = list(extract(path, "pptx"))[0]
    assert (
        page[:2] == (1, "slide")
        and page[2]
        == [("heading", "Momentum"), ("table", "Mass"), ("notes", "Explain inertia")]
        and page[3]
    )
    for name in ("../outside.xml", "ppt/vbaProject.bin"):
        path.write_bytes(package(dict(parts, **{name: "<x/>"})))
        with pytest.raises(InvalidDocument):
            inspect(path, "pptx")
    path.write_bytes(
        package(
            {
                "word/document.xml": "<document><body><p><pStyle val='Heading1'/><t>Course</t></p><p><t>Lesson</t></p></body></document>"
            }
        )
    )
    inspect(path, "docx")
    assert list(extract(path, "docx"))[0][2][0] == ("heading", "Course")


def wait(c, jid):
    for _ in range(120):
        j = c.get(f"/api/study/jobs/{jid}").json()
        if j["state"] not in {"processing", "queued"}:
            return j
        time.sleep(0.05)
    pytest.fail("Job did not terminate")


def upload(c, **params):
    r = c.post(
        "/api/documents",
        params=dict(extension="md", title="Lecture", **params),
        headers=HEAD,
        content="# Momentum\nMass and velocity determine momentum.".encode(),
    )
    assert r.status_code == 201, r.text
    row = r.json()
    assert wait(c, row["job_id"])["state"] == "completed"
    return row


def generate(c, ids, **kwargs):
    r = c.post("/api/study/generate", json=dict(documents=ids, **kwargs), headers=HEAD)
    assert r.status_code == 201, r.text
    j = wait(c, r.json()["job_id"])
    assert j["state"] == "completed", j
    return c.get("/api/study/artifacts/" + str(j["artifact_id"])).json()


def test_document_revision_cache_edits_and_deletion(client):
    c = client
    assert (
        c.post(
            "/api/documents?extension=pdf&title=x", headers=HEAD, content=b"broken"
        ).status_code
        == 422
    )
    d = upload(c)
    page = c.get(f"/api/documents/{d['id']}/revisions/{d['revision']}/pages/1").json()
    assert page["elements"][0]["kind"] == "heading"
    a = generate(c, [d["id"]])
    assert (
        a["provider"] == "deterministic" and a["statistics"]["words"] > 0 and a["links"]
    )
    assert generate(c, [d["id"]])["id"] == a["id"]
    res = c.patch(
        f"/api/study/artifacts/{a['id']}",
        headers=HEAD,
        json=dict(index=0, text="Edited", previous=a["items"][0]["text"]),
    )
    assert res.status_code == 200
    upload(c, replace=d["id"])
    assert c.get(f"/api/study/artifacts/{a['id']}").json()["outdated"]
    assert c.delete("/api/documents/" + str(d["id"]), headers=HEAD).status_code == 204
    assert c.get(f"/api/study/artifacts/{a['id']}").json()["edited"]


def test_combined_generation_and_mixed_privacy(client, monkeypatch):
    state = client.app.state
    with Session(state.engine) as db, db.begin():
        rec = Recording(title="Public lecture", media_metadata={"local_only": False})
        db.add(rec)
        db.flush()
        rid = rec.id
        rev = TranscriptRevision(recording_id=rid, number=1)
        db.add(rev)
        db.flush()
        db.add(
            Segment(
                recording_id=rid,
                revision_id=rev.id,
                text="Momentum is conserved.",
                start_ms=0,
                end_ms=2000,
            )
        )
    d = upload(client, recording_id=rid)
    state.settings.ai_provider = "automatic"
    monkeypatch.setattr(study, "available_local", lambda s: False)
    a = generate(
        client, [d["id"]], recording_id=rid, consent_documents=True, consent_text=True
    )
    assert {k[0] for k in a["links"]} == {"T", "D"} and a["fallback_reason"]
    with pytest.raises(PolicyDenied):
        study.cloud_gate(state, a["refs"], study.Selection())
    assert (
        client.post("/api/study/providers/gemini/test", headers=HEAD).status_code == 409
    )


def test_output_validation_quotes_options_deadlines():
    allowed = {"D1": {"text": "Lee agreed to send the report."}}
    data = dict(
        kind="action",
        text="Send report",
        cites=["D1"],
        owner="Lee",
        evidence=allowed["D1"]["text"],
    )

    def validate(**changes):
        return study.validate(
            study.Output(items=[study.Item(**(data | changes))]), allowed, "meeting"
        )

    assert validate()[0].deadline_text == ""
    for changes in [
        dict(deadline_text="Friday"),
        dict(cites=["T999"]),
        dict(owner="Jules"),
        dict(evidence="unrelated"),
    ]:
        with pytest.raises(TranscriptionError):
            validate(**changes)
    with pytest.raises(TranscriptionError):
        study.validate(
            study.Output(
                items=[study.Item(kind="quote", text="Invented", cites=["D1"])]
            ),
            allowed,
            "general",
        )


def test_source_privacy_and_quota_before_provider_send(client):
    from pydantic import SecretStr

    state = client.app.state
    s = state.settings
    s.ai_provider = "online"
    s.allow_cloud_processing = True
    s.allow_cloud_documents = True
    s.gemini_api_key = SecretStr("test")
    s.gemini_free_tier_confirmed = True
    s.gemini_max_requests_per_day = 1
    s.gemini_max_requests_per_minute = 1
    d = upload(client)
    refs = [["document", d["id"], d["revision"]]]
    selection = study.Selection(documents=[d["id"]], consent_documents=True)
    with Session(state.engine) as db, db.begin():
        db.add(Permission(scope="documents", allowed=True))
    with pytest.raises(PolicyDenied, match="restricted"):
        study.cloud_gate(state, refs, selection)
    client.patch(
        f"/api/documents/{d['id']}?local_only=false", headers=HEAD
    ).raise_for_status()
    scopes = study.cloud_gate(state, refs, selection)
    assert scopes == {"documents"}
    state.policy.reserve("generation", scopes)
    with pytest.raises(BudgetExceeded):
        study.call(state, "gemini", "public", refs, selection)
    with pytest.raises(PolicyDenied):
        study.cloud_gate(state, refs, study.Selection())


def test_malformed_local_model_output(client, monkeypatch):
    class Fake:
        def __init__(self, **kwargs):
            pass

        def __enter__(self):
            return self

        def __exit__(self, *args):
            pass

        def post(self, *args, **kwargs):
            return self

        def raise_for_status(self):
            return self

        def json(self):
            return {"done": True, "response": "invalid json"}

    monkeypatch.setattr(study.httpx, "Client", Fake)
    with pytest.raises(TranscriptionError, match="structured JSON"):
        study.call(client.app.state, "ollama", "public prompt", [], study.Selection())


def test_long_chunks_cover_every_character():
    units = {"T1": {"text": "momentum " * 2000}, "D2": {"text": "हिंदी " * 2500}}
    chunks = list(study.batches(units, 1800))
    assert len(chunks) > 10
    for k, u in units.items():
        assert (
            "".join(e["text"] for b in chunks for e in b if e["id"] == k) == u["text"]
        )


def test_interrupted_multi_chunk_generation_reuses_validated_parts(client, monkeypatch):
    from app.models import GenerationPart
    from sqlalchemy import select, func

    client.post(
        "/api/documents?extension=txt&title=Long",
        headers=HEAD,
        content=("Momentum is conserved. " * 700).encode(),
    ).raise_for_status()
    docs = client.get("/api/documents").json()
    did = docs[0]["id"]
    wait(client, docs[0]["job_id"])
    monkeypatch.setattr(study, "available_local", lambda _: True)
    messages = []
    failed = False

    def respond(state, provider, message, refs, s):
        nonlocal failed
        body = json.loads(message[message.index(". [") + 2 :])
        if len(messages) == 1 and not failed:
            failed = True
            raise TranscriptionError("Test interruption.")
        messages.append(message)
        keys = [x["id"] for x in body]
        keys = [
            k for group in keys for k in (group if isinstance(group, list) else [group])
        ]
        return study.Output(
            items=[
                study.Item(
                    kind="short_summary",
                    text="Momentum is conserved.",
                    cites=list(dict.fromkeys(keys)),
                )
            ]
        ), {}

    monkeypatch.setattr(study, "call", respond)
    j = client.post(
        "/api/study/generate", headers=HEAD, json={"documents": [did]}
    ).json()["job_id"]
    assert wait(client, j)["state"] == "failed"
    with Session(client.app.state.engine) as db:
        assert db.scalar(select(func.count()).select_from(GenerationPart)) == 1
    client.post(f"/api/jobs/{j}/retry", headers=HEAD).raise_for_status()
    result = wait(client, j)
    assert result["state"] == "completed", result
    assert messages.count(messages[0]) == 1 and any(
        "Consolidate" in m for m in messages
    )


def test_actual_adapter_routing_with_test_double(client, monkeypatch):
    doc = upload(client)
    monkeypatch.setattr(study, "available_local", lambda s: True)

    def call(state, provider, prompt, refs, selection):
        assert provider == "ollama"
        import re

        key = re.search(r'"id": "(D\d+)"', prompt)[1]
        return study.Output(
            items=[
                study.Item(
                    kind="quiz",
                    text="Choose the topic",
                    cites=[key],
                    answer="Momentum",
                    options=["Heat", "Momentum"],
                    explanation="The heading names momentum.",
                )
            ]
        ), {"input_tokens": 100}

    monkeypatch.setattr(study, "call", call)
    a = generate(client, [doc["id"]])
    assert a["model"] == "qwen3:1.7b" and a["items"][0]["kind"] == "quiz"
