import csv
import io
import json
import sqlite3
from datetime import date, datetime, timezone
from zipfile import ZipFile

from fastapi.testclient import TestClient
from icalendar import Calendar
from sqlalchemy.orm import Session
import pytest

from app.main import create_app
from app.models import (
    Recording,
    TranscriptRevision,
    Segment,
    Document,
    DocumentRevision,
    Page,
    Element,
    Job,
    Artifact,
    Capture,
    LocalGeneration,
    ProviderUsage,
)
from app.api.tasks import resolve
from app.services.exports.productivity import instant
from fastapi import HTTPException


@pytest.fixture
def client(settings):
    with TestClient(
        create_app(settings),
        base_url="http://localhost",
        headers={"X-MeetIntel": "workspace"},
    ) as c:
        with Session(c.app.state.engine) as db, db.begin():
            rec = Recording(
                title="Materials lecture",
                duration_ms=3600000,
                media_metadata={"mode": "lecture"},
            )
            doc = Document(title="Chemistry notes")
            db.add_all([rec, doc])
            db.flush()
            tr = TranscriptRevision(recording_id=rec.id, number=1, result_info={})
            job = Job(kind="extract", state="completed", payload={})
            db.add_all([tr, job])
            db.flush()
            segment = Segment(
                recording_id=rec.id,
                revision_id=tr.id,
                start_ms=1000,
                end_ms=11000,
                text="Sam will deliver the report tomorrow.",
            )
            dr = DocumentRevision(
                document_id=doc.id,
                number=1,
                file_path="fixture",
                info={"job_id": job.id},
            )
            db.add_all([segment, dr])
            db.flush()
            page = Page(revision_id=dr.id, document_id=doc.id, number=2, kind="slide")
            db.add(page)
            db.flush()
            element = Element(
                page_id=page.id,
                text="The assignment is due 03/04. Water freezes at zero degrees Celsius.",
                kind="paragraph",
            )
            db.add(element)
            db.flush()
            refs = [["recording", rec.id, tr.id], ["document", doc.id, dr.id]]
            links = {
                "T1": dict(
                    recording_id=rec.id,
                    transcript_revision_id=tr.id,
                    segment_id=segment.id,
                    start_ms=segment.start_ms,
                ),
                "D1": dict(
                    document_id=doc.id,
                    document_revision_id=dr.id,
                    element_id=element.id,
                    page_number=2,
                ),
            }
            card = {
                "kind": "flashcard",
                "text": "=SUM(1,2)",
                "answer": "<b>शून्य</b>",
                "explanation": "Water freezes.",
                "cites": ["T1", "D1"],
            }
            act = dict(
                kind="action",
                text="Deliver the report",
                owner="Sam",
                evidence=segment.text,
                deadline_text="tomorrow",
                cites=["T1"],
            )
            db.add(
                Artifact(
                    kind="meeting",
                    provider="ollama",
                    model="fixture",
                    cache_key="test",
                    details={"links": links, "refs": refs},
                    content=json.dumps([card, act]),
                )
            )
        yield c


def package(content):
    with ZipFile(io.BytesIO(content)) as z:
        assert json.loads(z.read("media")) == {}
        with sqlite3.connect(":memory:") as db:
            db.deserialize(z.read("collection.anki2"))
            assert db.execute("pragma integrity_check").fetchone() == ("ok",)
            assert db.execute("select count(*) from cards").fetchone() == (1,)
            return db.execute("select guid,flds,tags from notes").fetchone()


def test_deck_exports_and_stable_identity(client):
    c = client
    d = c.post(
        "/api/decks", json={"name": "Thermal science", "tags": ["study group"]}
    ).json()
    url = f"/api/decks/{d['id']}"
    params = {"artifact_id": 1, "indices": [0, 0]}
    assert c.post(url + "/cards", json=params).json() == {"added": 1}
    assert c.post(url + "/cards", json=params).json() == {"added": 0}
    for ext, delimiter in [("tsv", "\t"), ("csv", ",")]:
        rows = list(
            csv.reader(
                io.StringIO(c.get(url + "/export/" + ext).content.decode()),
                delimiter=delimiter,
            )
        )
        assert rows[1][0] == "'=SUM(1,2)" and rows[1][1] == "<b>शून्य</b>"
        assert "slide 2" in rows[1][3] and "1.000 s" in rows[1][3]
    res = c.get(url + "/export/apkg")
    assert res.status_code == 200, res.text[:80]
    guid, fields, tags = package(res.content)
    assert "&lt;b&gt;" in fields and "<b>" not in fields and "study_group" in tags
    card = c.get("/api/decks").json()[0]["cards"][0]
    cp = url + "/cards/" + str(card["id"])
    assert c.patch(
        cp,
        json={
            "front": "Edited question",
            "back": "Answer",
            "explanation": "Changed",
            "tags": ["Hindi"],
        },
    ).is_success
    after = package(c.get(url + "/export/apkg").content)
    assert after[0] == guid and "Edited question" in after[1]
    assert c.post(
        cp + "/reviews", json={"outcome": "known", "previous_reviews": 0}
    ).is_success
    assert (
        c.post(
            cp + "/reviews", json={"outcome": "known", "previous_reviews": 0}
        ).status_code
        == 409
    )
    saved = c.get("/api/decks").json()[0]["cards"][0]
    assert not saved["ready"] and saved["history"][0]["outcome"] == "known"
    assert c.post(url + "/cards", json=params).json() == {"added": 0}
    assert c.delete(cp).is_success and not c.get("/api/decks").json()[0]["cards"]


def test_task_suggestions_review_and_ics(client):
    c = client
    assert c.post("/api/tasks/suggestions").json() == {"added": 2}
    assert c.post("/api/tasks/suggestions").json() == {"added": 0}
    rows = c.get("/api/tasks").json()
    action = next(t for t in rows if t["owner"] == "Sam")
    assert action["due_day"] is None and action["original_date"] == "tomorrow"
    task = next(t for t in rows if not t["owner"])
    assert task["original_date"] == "03/04" and task["due_day"] is None
    tid = task["id"]
    url = f"/api/tasks/{tid}"
    export = {"ids": [tid], "include_source": False}
    assert c.post("/api/tasks/export/ics", json=export).status_code == 409
    assert c.post(url + "/state/accept").is_success
    assert c.post("/api/tasks/export/ics", json=export).status_code == 409
    payload = dict(
        title="Assignment review",
        original_date="replaced",
        due_day="2032-04-03",
        timezone="Asia/Kolkata",
        date_confirmed=True,
    )
    assert c.patch(url, json=payload).json()["original_date"] == "03/04"
    cal = Calendar.from_ical(c.post("/api/tasks/export/ics", json=export).content)
    event = cal.walk("VEVENT")[0]
    uid = str(event["uid"])
    assert event.decoded("dtstart") == date(2032, 4, 3) and event.decoded(
        "dtend"
    ) == date(2032, 4, 4)
    assert "Chemistry notes" not in str(event["description"])
    c.patch(url, json={**payload, "clock": "09:00", "title": "=deadline"})
    export.update(include_source=True, duration=45)
    timed = Calendar.from_ical(
        c.post("/api/tasks/export/ics", json=export).content
    ).walk("VEVENT")[0]
    assert (
        timed.decoded("dtstart") == datetime(2032, 4, 3, 3, 30, tzinfo=timezone.utc)
        and str(timed["uid"]) == uid
    )
    assert (
        timed.decoded("dtend") - timed.decoded("dtstart")
    ).total_seconds() == 2700 and "slide 2" in str(timed["description"])
    assert "'=deadline" in c.post("/api/tasks/export/csv", json=export).text
    assert (
        "sources" not in c.post("/api/tasks/export/json", json={"ids": [tid]}).json()[0]
    )
    assert c.post(url + "/state/complete").json()["completed"]
    assert c.post(url + "/state/reopen").json()["completed"] is False
    assert c.delete(url).is_success
    assert c.post("/api/tasks/suggestions").json()["added"] == 0
    assert resolve("tomorrow", date(2030, 12, 31)) == "2031-01-01"


def test_time_boundaries():
    for day, clock in [("2026-11-01", "01:30"), ("2026-03-08", "02:30")]:
        with pytest.raises(HTTPException):
            instant(day, clock, "America/New_York")


def test_dashboard_preferences_and_usage(client):
    c = client
    o = c.get("/api/product/overview").json()
    assert (
        o["recordings"],
        o["hours"],
        o["lectures"],
        o["meetings"],
        o["documents"],
        o["transcriptions"],
    ) == (1, 1, 1, 0, 1, 1)
    p = c.get("/api/product/preferences").json()
    assert p["ai_provider"] == "offline" and not any(
        "key" in k or "token" in k for k in p
    )
    assert (
        c.put(
            "/api/product/preferences", json={**p, "app_timezone": "Somewhere/Invalid"}
        ).status_code
        == 422
    )
    assert c.put(
        "/api/product/preferences",
        json={**p, "output_language": "Hindi", "gemini_max_requests_per_day": 2},
    ).is_success
    assert c.get("/api/product/preferences").json()["output_language"] == "Hindi"
    with Session(c.app.state.engine) as db, db.begin():
        db.add(
            LocalGeneration(
                model="qwen3:1.7b",
                usage={"status": "success", "latency_seconds": 1.5, "output_tokens": 9},
            )
        )
        db.add(
            ProviderUsage(
                model="test-batch",
                service="batch",
                audio_seconds=120,
                reported_usage={"status": "quota_error"},
            )
        )
    usage = c.get("/api/product/usage").json()["models"]
    assert any(
        v["model"] == "qwen3:1.7b" and v["successes"] == 1 and v["output_tokens"] == 9
        for v in usage
    )
    batch = next(v for v in usage if v["model"] == "test-batch")
    assert batch["audio_minutes"] == 2 and batch["quota_errors"] == 1
    assert batch["latency_seconds"] is None and batch["sent_minutes"] is None


def test_recording_anchor_and_suggestion_lifecycle(client):
    c = client
    with Session(c.app.state.engine) as db, db.begin():
        # Local midnight in India falls on the next date at this UTC timestamp.
        db.add(
            Capture(
                id="verified-session",
                recording_id=1,
                status="saved",
                options={},
                created_at=datetime(2030, 6, 30, 20, 0),
            )
        )
    assert c.post("/api/tasks/suggestions").is_success
    task = next(t for t in c.get("/api/tasks").json() if t["owner"] == "Sam")
    assert task["due_day"] == "2030-07-02" and not task["date_confirmed"]
    url = "/api/tasks/" + str(task["id"])
    assert c.post(url + "/state/reject").json()["status"] == "rejected"
    assert c.post(url + "/state/complete").status_code == 409
    assert (
        c.post("/api/tasks/export/json", json={"ids": [task["id"]]}).status_code == 409
    )
    assert c.post("/api/tasks/suggestions").json() == {"added": 0}


def test_manual_event_filters_and_source_removal(client):
    c = client
    future = c.post(
        "/api/tasks",
        json={
            "title": "Exam",
            "due_day": "2088-11-25",
            "timezone": "Asia/Kolkata",
            "date_confirmed": True,
        },
    ).json()
    past = c.post(
        "/api/tasks",
        json={
            "title": "Project",
            "due_day": "2000-11-25",
            "timezone": "UTC",
            "date_confirmed": True,
            "priority": "high",
        },
    ).json()
    assert future["timing"] == "upcoming" and past["timing"] == "overdue"
    events = Calendar.from_ical(
        c.post("/api/tasks/export/ics", json={"upcoming": True}).content
    ).walk("VEVENT")
    assert [str(e["summary"]) for e in events] == ["Exam"]
    d = c.post("/api/decks", json={"name": "Manual"}).json()["id"]
    endpoint = f"/api/decks/{d}/cards/manual"
    body = {"source_key": "D1", "revision_id": 1, "front": "Water?", "back": "Zero."}
    assert c.post(endpoint, json=body).is_success
    assert c.post(endpoint, json=dict(body, front="  WATER? ")).status_code == 409
    assert c.post(endpoint, json=dict(body, revision_id=87)).status_code == 409
    with Session(c.app.state.engine) as db, db.begin():
        db.delete(db.get(Document, 1))
    card = c.get("/api/decks").json()[0]["cards"][0]
    assert card["sources"][0]["available"] is False
    res = c.post(
        f"/api/decks/{d}/cards/{card['id']}/reviews",
        json={"outcome": "review", "previous_reviews": 0},
    ).json()
    delta = datetime.fromisoformat(res["due"]) - datetime.utcnow()
    assert 590 < delta.total_seconds() <= 600


def test_existing_decks_and_deadlines_upgrade(settings):
    from app.core.database import connect, migrate

    engine = connect(settings)
    try:
        migrate(engine, "0007")
        with engine.begin() as conn:
            conn.exec_driver_sql("INSERT INTO decks(name) VALUES ('Earlier deck')")
            conn.exec_driver_sql(
                "INSERT INTO cards(deck_id,front,back) VALUES (1,'Earlier question','A'),(1,'earlier question','B')"
            )
            conn.exec_driver_sql(
                "INSERT INTO tasks(title,due_at) VALUES ('Earlier task','2031-11-01 09:00:00')"
            )
        migrate(engine)
        with engine.connect() as conn:
            assert conn.exec_driver_sql(
                "SELECT count(DISTINCT uid),count(question_key) FROM cards"
            ).one() == (2, 1)
            assert conn.exec_driver_sql(
                "SELECT due_day,json_extract(details,'$.clock'),status FROM tasks"
            ).one() == ("2031-11-01", "09:00", "accepted")
    finally:
        engine.dispose()
