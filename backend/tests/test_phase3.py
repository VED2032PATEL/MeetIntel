import struct
from contextlib import asynccontextmanager
from types import SimpleNamespace
import pytest
from fastapi.testclient import TestClient
from sqlalchemy.orm import Session
from app.api.live import unpack
from app.main import create_app
from app.models import Capture, Recording, Segment, TranscriptRevision, Word
from app.services.transcription.diarization import align
from app.services.ai.policy import BudgetExceeded

HEAD = {"X-MeetIntel": "workspace"}
ORIGIN = {"origin": "http://127.0.0.1:5173", "host": "localhost"}
FRAME = struct.pack("<IId", 0, 0, 100.0) + bytes(3200)


@pytest.fixture
def client(settings):
    with TestClient(create_app(settings), base_url="http://localhost") as client:
        yield client


def test_frame_validation():
    assert unpack(FRAME, 0, 0) == (bytes(3200), 100.0)
    assert unpack(FRAME, 1, 1600) is None
    for data in (
        FRAME[:12],
        FRAME + b"x",
        struct.pack("<IId", 0, 1, 100.0) + bytes(10),
        struct.pack("<IId", 1, 0, 100.0) + bytes(10),
    ):
        with pytest.raises(ValueError):
            unpack(data, 0, 0)


def test_live_permissions(client):
    for confirmation in (True, False):
        res = client.post(
            "/api/live",
            headers=HEAD,
            json={
                "provider": "cloud",
                "live_consent": confirmation,
                "participant_permission": True,
            },
        )
        assert res.status_code == 403


def test_socket_order_disconnect_and_recovery(client, monkeypatch):
    from app.services.live.local import LocalWindows

    monkeypatch.setattr(LocalWindows, "load", lambda self: None)
    monkeypatch.setattr(LocalWindows, "decode", lambda *args: ("recognized", "", 100))
    sid = client.post("/api/live", headers=HEAD, json={"provider": "automatic"}).json()[
        "session_id"
    ]
    with client.websocket_connect("/api/live/" + sid, headers=ORIGIN) as ws:
        assert (
            ws.receive_json()["type"] == "warning"
        )  # offline automatic chooses local before any upload
        assert ws.receive_json()["type"] == "status"
        assert ws.receive_json()["type"] == "connected"
        ws.send_bytes(FRAME)
        assert ws.receive_json()["next_seq"] == 1
        ws.send_bytes(FRAME)
        assert ws.receive_json()["next_seq"] == 1
        ws.send_json({"type": "pause"})
        events = [ws.receive_json() for _ in range(3)]
        assert [e["type"] for e in events] == ["final", "interim", "status"]
        assert events[0]["captured_ms"] == 100
        assert events[0]["event_id"] < events[1]["event_id"]
        ws.send_json({"type": "resume"})
        assert ws.receive_json()["type"] == "status"
        ws.send_json({"type": "end"})
        assert ws.receive_json()["samples"] == 1600
    with Session(client.app.state.engine) as db:
        assert db.get(Capture, sid).status == "ended"
    sid = client.post("/api/live", headers=HEAD, json={}).json()["session_id"]
    with client.websocket_connect("/api/live/" + sid, headers=ORIGIN) as ws:
        ws.receive_json()
        ws.receive_json()
    with Session(client.app.state.engine) as db:
        assert db.get(Capture, sid).status == "interrupted"


def test_cloud_budget_fallback_uses_only_future_frames(client, monkeypatch):
    import asyncio
    from app.api import live
    from app.services.live.local import LocalWindows

    monkeypatch.setattr(live, "authorize", lambda *args: None)
    monkeypatch.setattr(LocalWindows, "load", lambda self: None)
    calls = []

    async def feed(self, data, start, flush=False):
        calls.append((len(data), start))

    monkeypatch.setattr(LocalWindows, "feed", feed)

    class Stream:
        async def events(self):
            await asyncio.Future()
            yield

        async def send(self, data):
            raise BudgetExceeded("Daily live limit reached.")

    @asynccontextmanager
    async def open_stream(hint):
        yield Stream()

    monkeypatch.setattr(client.app.state.providers.cloud_live, "open", open_stream)
    sid = client.post(
        "/api/live",
        headers=HEAD,
        json={
            "provider": "automatic",
            "live_consent": True,
            "participant_permission": True,
        },
    ).json()["session_id"]
    with client.websocket_connect("/api/live/" + sid, headers=ORIGIN) as ws:
        assert ws.receive_json()["provider"] == "Google"
        ws.send_bytes(FRAME)
        assert [ws.receive_json()["type"] for _ in range(4)] == [
            "warning",
            "status",
            "connected",
            "ack",
        ]
        ws.send_bytes(struct.pack("<IId", 1, 1600, 200.0) + bytes(3200))
        assert ws.receive_json()["next_seq"] == 2
        ws.send_json({"type": "end"})
        assert ws.receive_json()["type"] == "end"
    assert calls == [(3200, 1600), (0, 3200)]


def test_activity_overlap_and_uncertainty():
    tr = [
        dict(id=i, start_ms=a, end_ms=b)
        for i, (a, b) in enumerate([(0, 300), (300, 600), (900, 1000)])
    ]
    edits, activity = align(tr, [(0, 600, "A"), (100, 200, "A"), (300, 800, "B")], 1000)
    assert activity["speaking_ms"] == {"A": 600, "B": 500}
    assert [edits[i]["speaker"] for i in range(3)] == ["A", None, None]


def test_revisions_export_organization_and_delete(client):
    engine = client.app.state.engine
    with Session(engine) as db, db.begin():
        row = Recording(title="Meeting", duration_ms=2000)
        db.add(row)
        db.flush()
        rid = row.id
        rev = TranscriptRevision(
            recording_id=rid,
            number=1,
            result_info=dict(
                text="Hello", status="completed", provider="faster-whisper"
            ),
        )
        db.add(rev)
        db.flush()
        seg = Segment(
            recording_id=rid,
            revision_id=rev.id,
            text="Hello",
            start_ms=120,
            end_ms=1321,
        )
        db.add(seg)
        db.flush()
        sid = seg.id
        db.add(Word(segment_id=sid, text="Hello", start_ms=120, end_ms=1321))
    url = f"/api/recordings/{rid}"
    body = {
        "edits": [{"id": sid, "text": "नमस्ते & hello", "speaker": "Guest"}],
        "revision": 1,
    }
    assert (
        client.post(url + "/revisions", headers=HEAD, json=body).json()["revision"] == 2
    )
    assert client.post(url + "/revisions", headers=HEAD, json=body).status_code == 409
    assert client.get(url + "/revisions/1").json()["segments"][0]["words"]
    assert not client.get(url + "/transcript").json()["segments"][0]["words"]
    for fmt, expected in [
        ("srt", "00:00:00,120 --> 00:00:01,321"),
        ("vtt", "WEBVTT\n\n00:00:00.120"),
        ("txt", "[00:00:00.120"),
    ]:
        result = client.get(url + "/subtitles/" + fmt)
        assert expected in result.text and "Guest: नमस्ते" in result.text
    assert client.put(
        url + "/organization",
        headers=HEAD,
        json=dict(
            title="Seminar", folder="Work", tags=["Hindi", "Hindi"], favourite=True
        ),
    ).is_success
    entry = client.get("/api/catalog").json()[0]
    assert (entry["title"], entry["folder"], entry["tags"], entry["favourite"]) == (
        "Seminar",
        "Work",
        ["Hindi"],
        True,
    )
    assert client.delete(url, headers=HEAD).status_code == 204
    assert client.get("/api/catalog").json() == []
    assert client.get(url + "/revisions/1").status_code == 404


def test_cloud_interim_and_final_across_turns():
    import asyncio
    from app.services.ai.providers.gemini import GeminiStream

    class SessionDouble:
        turns = 0

        async def receive(self):
            self.turns += 1
            item = SimpleNamespace(text=f"turn {self.turns}", end_offset="1.5s")
            for interim in (True, False):
                yield SimpleNamespace(
                    go_away=None,
                    server_content=SimpleNamespace(
                        interim_input_transcription=item if interim else None,
                        input_transcription=None if interim else item,
                        turn_complete=not interim,
                    ),
                )

    async def run():
        stream = GeminiStream(SessionDouble(), None, 0).events()
        events = [await anext(stream) for _ in range(6)]
        await stream.aclose()
        return events

    events = asyncio.run(run())
    assert [e[0] for e in events] == ["interim", "final", "turn_end"] * 2
    assert events[4] == ("final", "turn 2", "1.5s")


def test_local_overlapping_windows_commit_a_word_once(settings):
    pytest.importorskip("numpy")
    from app.services.live.local import LocalWindows

    calls = iter(
        [
            [(4.4, 4.6, " hello"), (4.7, 4.9, " world")],
            [(0.1, 0.3, " hello"), (0.4, 0.6, " world")],
        ]
    )

    class Model:
        def transcribe(self, audio, **kwargs):
            words = [SimpleNamespace(start=a, end=b, word=t) for a, b, t in next(calls)]
            return [SimpleNamespace(words=words)], None

    local = LocalWindows(SimpleNamespace(settings=settings), "tiny", None)
    local.model = Model()
    first = local.decode(bytes(160000), 0, False)
    second = local.decode(bytes(22400), 4300, True)
    assert first == ("hello", "world", 4600)
    assert second == ("world", "", 4900)
    local.pool.shutdown()


def test_window_offsets_and_overlap(monkeypatch, settings, engine):
    import asyncio
    from app.services.live.local import LocalWindows

    provider = SimpleNamespace(settings=settings)
    windows = LocalWindows(provider, "tiny", "en")
    sizes = []

    def decode(data, start, tail):
        sizes.append((len(data), start, tail))
        return "", "", start

    monkeypatch.setattr(windows, "decode", decode)

    async def run():
        for i in range(95):
            await windows.feed(bytes(3200), i * 1600)
        await windows.feed(b"", 152000, True)
        await windows.close()

    asyncio.run(run())
    assert sizes == [(160000, 0, False), (160000, 4300, False), (28800, 8600, True)]
