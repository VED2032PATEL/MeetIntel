import threading
import time
import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.main import create_app
from app.models import Permission, TranscriptRevision
from app.schemas.transcription import TranscriptResult, TranscriptSegment, Interval
from app.services.transcription.errors import CloudUnavailable, TranscriptionError
from test_media import fixture_bytes

HEADERS = {"X-MeetIntel": "workspace"}


def finished(client, jid):
    for _ in range(150):
        job = client.get(f"/api/jobs/{jid}").json()
        if job["state"] not in ("queued", "processing"):
            return job
        time.sleep(0.03)
    pytest.fail("Job did not finish")


def result(media, rid, duration, options, progress):
    progress(80)
    word = Interval(text="test", start_ms=10, end_ms=80, speaker="chunk 1")
    return TranscriptResult(
        recording_id=rid,
        duration_ms=duration,
        language="en",
        text="test",
        provider="faster-whisper",
        model="base",
        processing_seconds=0.1,
        device="cpu",
        segments=[TranscriptSegment(**word.model_dump(), words=[word])],
    )


def test_cancel_duplicate_retry_and_reopen(settings):
    entered, release = threading.Event(), threading.Event()

    def slow(*args):
        entered.set()
        assert release.wait(3)
        return result(*args)

    app = create_app(settings)
    with TestClient(app, base_url="http://localhost", headers=HEADERS) as c:
        app.state.providers.local_batch.recognize = slow
        item = c.post(
            "/api/recordings?extension=wav&title=Example", content=fixture_bytes("wav")
        ).json()
        rid, jid = item["id"], item["job_id"]
        assert entered.wait(2)
        assert (
            c.post(f"/api/recordings/{rid}/transcriptions", json={}).status_code == 409
        )
        assert c.delete(f"/api/recordings/{rid}").status_code == 409
        assert c.post(f"/api/jobs/{jid}/cancel").status_code == 200
        release.set()
        assert c.get(f"/api/recordings/{rid}/transcript").json() is None
        assert c.post(f"/api/jobs/{jid}/retry").status_code == 200
        assert finished(c, jid)["state"] == "completed"
        with Session(app.state.engine) as db:
            assert len(db.scalars(select(TranscriptRevision)).all()) == 1
    with TestClient(
        create_app(settings), base_url="http://localhost", headers=HEADERS
    ) as c:
        tr = c.get(f"/api/recordings/{rid}/transcript").json()
        assert tr["segments"][0]["words"][0]["end_ms"] == 80 and tr["revision"] == 1
        assert c.delete(f"/api/recordings/{rid}").status_code == 204


@pytest.mark.parametrize(
    "failure,expected",
    [
        (CloudUnavailable("Service unavailable."), "completed"),
        (TranscriptionError("Provider safety restriction."), "failed"),
    ],
)
def test_automatic_runtime_fallback_only_for_eligible_failures(
    settings, failure, expected
):
    from pydantic import SecretStr

    settings = settings.model_copy(
        update=dict(
            ai_provider="automatic",
            transcription_provider="auto",
            gemini_api_key=SecretStr("test-only"),
            gemini_free_tier_confirmed=True,
            allow_cloud_processing=True,
            allow_cloud_audio=True,
            gemini_max_requests_per_day=8,
            gemini_max_requests_per_minute=4,
            gemini_max_audio_minutes_per_day=10,
        )
    )
    app = create_app(settings)

    def fail(*args):
        args[-1](60)
        raise failure

    with TestClient(app, base_url="http://localhost", headers=HEADERS) as c:
        app.state.providers.cloud_batch.recognize = fail
        app.state.providers.local_batch.recognize = result
        c.put("/api/permissions/audio", json={"allowed": True}).raise_for_status()
        item = c.post(
            "/api/recordings?extension=wav&title=Test&provider=automatic&cloud_consent=true",
            content=fixture_bytes("wav"),
        ).json()
        assert finished(c, item["job_id"])["state"] == expected
        tr = c.get(f"/api/recordings/{item['id']}/transcript").json()
        if expected == "completed":
            assert (
                tr["provider"] == "faster-whisper"
                and tr["fallback_reason"] == "Service unavailable."
            )
        else:
            assert tr is None
        assert c.get(f"/api/recordings/{item['id']}/playback").status_code == 200
