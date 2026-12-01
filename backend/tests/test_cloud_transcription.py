from contextlib import nullcontext
from types import SimpleNamespace as Obj
import wave

from pydantic import SecretStr, ValidationError
import pytest
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.models import Permission, ProviderFile, ProviderUsage, Recording
from app.schemas.transcription import Interval, TranscriptSegment, TranscriptionOptions
from app.services.ai.policy import ProviderPolicy, PolicyDenied, BudgetExceeded
from app.services.ai.providers.gemini import GeminiTranscribe
from app.services.transcription.chunks import (
    Chunk,
    audio_chunks,
    merge_words,
    parse_response,
)
from app.services.transcription.cloud import classify_error, cloud_slot
from app.services.transcription.errors import (
    CloudUnavailable,
    IncompleteTranscript,
    TranscriptionError,
)


def audio(path, seconds=1):
    with wave.open(str(path), "wb") as w:
        w.setparams((1, 2, 16000, 0, "NONE", ""))
        w.writeframes(b"\x00\x08" * int(16000 * seconds))
    return path


def response(text="hello", end="0.9s"):
    annotation = Obj(
        type="word_info",
        text=text,
        start_offset="0.1s",
        end_offset=end,
        speaker="spk_1",
    )
    return Obj(
        status="completed",
        output_text=text,
        usage=None,
        steps=[Obj(type="model_output", content=[Obj(annotations=[annotation])])],
    )


def test_chunk_offsets_all_samples_and_speaker_scope(tmp_path):
    path = audio(tmp_path / "a.wav", 22.5)
    with audio_chunks(path, tmp_path, 10, 2) as chunks:
        spans = []
        for chunk in chunks:
            spans.append((chunk.start_ms, chunk.duration_ms))
            result = response(end=f"{chunk.duration_ms / 1000}s")
            words, _, _ = parse_response(result, chunk)
            assert words[0].start_ms == chunk.start_ms + 100
            assert words[0].speaker.startswith(f"Chunk {chunk.number} ")
        assert spans == [(0, 10000), (8000, 10000), (16000, 6500)]
    assert list(tmp_path.iterdir()) == [path]


def test_merge_overlap_and_invalid_time():
    def w(text, start):
        return Interval(text=text, start_ms=start, end_ms=start + 200)

    a = [w("one", 7000), w("two", 8500)]
    assert [
        i.text
        for i in merge_words(a, [w("two", 8540), w("three", 10050)], 8000, 2000)[0]
    ] == ["one", "two", "three"]
    assert merge_words(a, [w("different", 8500), w("end", 10000)], 8000, 2000)[1]
    with pytest.raises(ValidationError):
        TranscriptSegment(text="test", start_ms=0, end_ms=100, words=a)


@pytest.mark.parametrize("reason", ["status", "truncated", "annotations", "duration"])
def test_incomplete_response_fails(tmp_path, reason):
    chunk = Chunk(audio(tmp_path / "test.wav", 5), 0, 5000, 1)
    result = response(end="5s")
    if reason == "status":
        result.status = "failed"
    if reason == "truncated":
        result = response(end="0.5s")
    if reason == "annotations":
        result.steps = []
    if reason == "duration":
        result = response(end="6s")
    with pytest.raises(IncompleteTranscript):
        parse_response(result, chunk)


@pytest.fixture
def cloud(settings, engine):
    s = settings.model_copy(
        update=dict(
            ai_provider="online",
            transcription_provider="gemini",
            allow_cloud_processing=True,
            allow_cloud_audio=True,
            gemini_free_tier_confirmed=True,
            gemini_api_key=SecretStr("test-only"),
            gemini_max_requests_per_minute=10,
            gemini_max_requests_per_day=10,
            gemini_max_audio_minutes_per_day=10,
        )
    )
    with Session(engine) as db, db.begin():
        db.add(Recording(id=1, title="Test"))
        db.add(Permission(scope="audio", allowed=True))
    return GeminiTranscribe(ProviderPolicy(s, engine))


def test_guardrails_and_concurrency(cloud):
    p = cloud.policy
    with cloud_slot(p), pytest.raises(CloudUnavailable), cloud_slot(p):
        pass
    p.settings.gemini_max_requests_per_day = None
    with pytest.raises(PolicyDenied):
        p.reserve("batch", {"audio"})
    p.settings.gemini_max_requests_per_day = 1
    p.reserve("batch", {"audio"}, 2)
    with pytest.raises(BudgetExceeded):
        p.reserve("batch", {"audio"}, 2)


@pytest.mark.parametrize("fail_cleanup", [False, True])
def test_cloud_protocol_usage_cleanup(cloud, engine, tmp_path, fail_cleanup):
    calls = []

    def upload(file):
        calls.append("upload")
        with wave.open(file) as w:
            assert w.getframerate() == 16000
        return Obj(name="files/test", uri="test-uri")

    def remove(name):
        calls.append("delete")
        if fail_cleanup:
            raise ConnectionError

    def infer(**args):
        calls.append("model")
        config = args["generation_config"]["transcription_config"]
        assert config["mode"] == {
            "type": "verbatim",
            "timestamp_granularities": ["word"],
            "diarization_mode": "speaker",
        }
        assert args["store"] is False and config["language_codes"] == ["hi-IN"]
        return response()

    cloud.client = lambda: nullcontext(
        Obj(files=Obj(upload=upload, delete=remove), interactions=Obj(create=infer))
    )
    media = audio(tmp_path / "a.wav")
    options = TranscriptionOptions(provider="cloud", language="hi")
    with pytest.raises(PolicyDenied):
        cloud.recognize(media, 1, 1000, options, lambda p: None)
    assert not calls
    options.cloud_consent = True
    result = cloud.recognize(media, 1, 1000, options, lambda p: None)
    assert result.segments[0].words[0].start_ms == 100 and result.language is None
    assert (
        calls == ["upload", "model", "delete"] and bool(result.warnings) == fail_cleanup
    )
    with Session(engine) as db:
        assert db.scalar(select(func.count(ProviderFile.id))) == int(fail_cleanup)
        assert db.scalar(select(func.count(ProviderUsage.id))) == 2


@pytest.mark.parametrize(
    "code,retry", [(401, False), (403, False), (400, False), (429, True), (503, True)]
)
def test_safe_fallback_categories(code, retry):
    error = Exception("private upstream data")
    error.code = code
    failure = classify_error(error)
    assert (
        isinstance(failure, TranscriptionError)
        and isinstance(failure, CloudUnavailable) == retry
    )
    assert "private" not in str(failure)
