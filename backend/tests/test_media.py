from array import array
from fractions import Fraction
import io
import wave

import av
from fastapi.testclient import TestClient
import pytest

from app.main import create_app


def fixture_bytes(extension):
    target = io.BytesIO()
    container, codec = {
        "mp3": ("mp3", "libmp3lame"),
        "wav": ("wav", "pcm_s16le"),
        "m4a": ("mp4", "aac"),
        "flac": ("flac", "flac"),
        "ogg": ("ogg", "libopus"),
        "webm": ("webm", "libopus"),
        "mkv": ("matroska", "libopus"),
        "mp4": ("mp4", "aac"),
        "mov": ("mov", "aac"),
    }[extension]
    with av.open(target, "w", format=container) as output:
        audio = output.add_stream(codec, rate=48000)
        audio.layout = "mono"
        video = None
        if extension in ("mp4", "mkv", "mov", "webm"):
            video = output.add_stream(
                "libvpx-vp9" if extension == "webm" else "mpeg4", rate=10
            )
            video.width = video.height = 32
            video.pix_fmt = "yuv420p"
        for i in range(3):
            frame = av.AudioFrame(format="s16", layout="mono", samples=4800)
            frame.planes[0].update(array("h", [300, -300] * 2400).tobytes())
            frame.sample_rate, frame.time_base, frame.pts = (
                48000,
                Fraction(1, 48000),
                i * 4800,
            )
            output.mux(audio.encode(frame))
            if video:
                picture = av.VideoFrame(32, 32, "yuv420p")
                for plane in picture.planes:
                    plane.update(bytes(plane.buffer_size))
                output.mux(video.encode(picture))
        output.mux(audio.encode(None))
        if video:
            output.mux(video.encode(None))
    return target.getvalue()


@pytest.fixture
def client(settings):
    with TestClient(
        create_app(settings),
        base_url="http://localhost",
        headers={"X-MeetIntel": "workspace"},
    ) as client:
        yield client


@pytest.mark.parametrize(
    "extension", ["mp3", "wav", "m4a", "flac", "ogg", "webm", "mp4", "mkv", "mov"]
)
def test_formats_lifecycle_playback(client, extension):
    response = client.post(
        "/api/recordings",
        params={
            "title": "../../Do not use as filename",
            "extension": extension,
            "transcribe": False,
        },
        content=fixture_bytes(extension),
    )
    assert response.status_code == 201, response.text
    rid = response.json()["id"]
    row = client.get(f"/api/recordings/{rid}").json()
    assert row["metadata"]["video_streams"] == int(
        extension in ("mp4", "mkv", "mov", "webm")
    )
    assert not row["jobs"] and "media_path" not in row
    url = f"/api/recordings/{rid}/playback"
    raw = client.get(url).content
    with wave.open(io.BytesIO(raw)) as w:
        assert (w.getframerate(), w.getnchannels(), w.getsampwidth()) == (16000, 1, 2)
        assert abs(row["duration_ms"] - w.getnframes() / 16) <= 1
    partial = client.get(url, headers={"Range": "bytes=44-75"})
    assert partial.status_code == 206 and partial.content == raw[44:76]
    assert client.get(url, headers={"Range": "bytes=999999999-"}).status_code == 416
    assert client.delete(f"/api/recordings/{rid}").status_code == 204
    assert client.get(url).status_code == 404


def test_rejected_uploads_leave_no_files(client, settings):
    settings.max_upload_size_mb = 1
    url = "/api/recordings?title=test&extension=wav&transcribe=false"
    for data in (b"", b"not audio", fixture_bytes("wav")[:-4000], fixture_bytes("mp3")):
        assert client.post(url, content=data).status_code == 422
    assert (
        client.post(url, content=(b"x" * 600000 for _ in range(2))).status_code == 413
    )
    assert (
        client.post(
            url.replace("extension=wav", "extension=../wav"), content=b"x"
        ).status_code
        == 422
    )
    assert not client.get("/api/recordings").json()
    assert not list((settings.data_dir / "recordings").iterdir())


def test_cloud_needs_recording_confirmation(client):
    response = client.post(
        "/api/recordings?title=a&extension=wav&provider=cloud",
        content=fixture_bytes("wav"),
    )
    assert response.status_code == 422
