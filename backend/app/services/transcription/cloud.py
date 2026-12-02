from contextlib import contextmanager
from time import monotonic

import httpx
from filelock import FileLock, Timeout
from sqlalchemy.orm import Session

from app.models import ProviderFile, ProviderUsage
from app.schemas.transcription import TranscriptResult
from app.services.ai.policy import PolicyDenied
from .chunks import audio_chunks, merge_words, parse_response, segments_from_words
from .errors import CloudUnavailable, TranscriptionError


@contextmanager
def cloud_slot(policy):
    root = policy.settings.data_dir
    for i in range(policy.settings.gemini_max_concurrent_jobs):
        lock = FileLock(root / f"cloud-batch-{i}.lock")
        try:
            lock.acquire(timeout=0)
        except Timeout:
            continue
        try:
            yield
        finally:
            lock.release()
        return
    raise CloudUnavailable("Concurrent cloud job limit reached.")


def classify_error(exc):
    code = (
        getattr(exc, "code", None)
        or getattr(exc, "status_code", None)
        or getattr(getattr(exc, "response", None), "status_code", None)
    )
    if (
        code in (401, 403)
        or code == 400
        and any(k in str(exc).lower() for k in ("api_key_invalid", "api key not valid"))
    ):
        return TranscriptionError(
            "Google rejected the API key or project permission. Check backend configuration."
        )
    if code == 429:
        return CloudUnavailable("Google's project quota was exhausted.")
    transport = type(
        exc
    ).__module__ == "google.genai._gaos.errors.no_response_error" or any(
        base.__module__.startswith("httpx2") and base.__name__ == "TransportError"
        for base in type(exc).__mro__
    )
    if (
        code in (408, 500, 502, 503, 504)
        or transport
        or isinstance(exc, (ConnectionError, TimeoutError, httpx.TransportError))
    ):
        return CloudUnavailable(
            "The Gemini service or connection was temporarily unavailable."
        )
    return TranscriptionError(
        "Google declined the transcription request. Check project access and content restrictions."
    )


def process_chunk(adapter, client, chunk, options, recording_id, checkpoint, warnings):
    policy = adapter.policy
    config = {"mode": {"type": "verbatim", "timestamp_granularities": ["word"]}}
    if options.diarization:
        config["mode"]["diarization_mode"] = "speaker"
    hints = {"en": ["en-US"], "hi": ["hi-IN"], "hinglish": ["hi-IN", "en-US"]}
    if options.language in hints:
        config["language_codes"] = hints[options.language]
    for attempt in range(policy.settings.gemini_max_retries + 1):
        checkpoint()
        upload_id = policy.reserve("batch", {"audio"}, chunk.duration_ms / 1000)
        remote = None
        try:
            with policy.measure(upload_id):
                remote = client.files.upload(file=str(chunk.path))
            with Session(policy.engine) as db, db.begin():
                db.add(ProviderFile(recording_id=recording_id, remote_name=remote.name))
            checkpoint()
            usage_id = policy.reserve("batch", {"audio"})
            with policy.measure(usage_id):
                result = client.interactions.create(
                    model=policy.settings.gemini_transcription_model,
                    input=[
                        {"type": "audio", "uri": remote.uri, "mime_type": "audio/wav"}
                    ],
                    generation_config={"transcription_config": config},
                    store=False,
                    timeout=policy.settings.gemini_timeout_seconds,
                    automatic_continuation=False,
                )
            usage = getattr(result, "usage", None)
            if usage:
                with Session(policy.engine) as db, db.begin():
                    db.get(ProviderUsage, usage_id).reported_usage = {
                        **(db.get(ProviderUsage, usage_id).reported_usage or {}),
                        **{
                            k: v
                            for k, v in usage.model_dump().items()
                            if isinstance(v, int)
                        },
                    }
            checkpoint()
            return parse_response(result, chunk)
        except (TranscriptionError, PolicyDenied):
            raise
        except Exception as exc:
            failure = classify_error(exc)
            if (
                not isinstance(failure, CloudUnavailable)
                or attempt >= policy.settings.gemini_max_retries
            ):
                raise failure from None
        finally:
            if remote is not None:
                try:
                    client.files.delete(name=remote.name)
                except Exception:
                    warnings.append(
                        "Temporary Google file cleanup is pending. Retry deletion in Settings."
                    )
                else:
                    with Session(policy.engine) as db, db.begin():
                        db.query(ProviderFile).filter_by(
                            remote_name=remote.name
                        ).delete()


def recognize(adapter, media, recording_id, duration_ms, options, progress):
    if not options.cloud_consent:
        raise PolicyDenied("Confirm Google audio processing for this recording.")
    policy = adapter.policy
    with Session(policy.engine) as db:
        policy.check(db, "batch", {"audio"})
    started = monotonic()
    words, warnings, languages = [], [], set()
    uncertain = False
    percent = 1
    with (
        cloud_slot(policy),
        adapter.client() as client,
        audio_chunks(
            media,
            policy.settings.data_dir,
            policy.settings.gemini_chunk_seconds,
            policy.settings.gemini_overlap_seconds,
        ) as chunks,
    ):
        for chunk in chunks:
            incoming, language, text = process_chunk(
                adapter,
                client,
                chunk,
                options,
                recording_id,
                lambda: progress(percent),
                warnings,
            )
            words, ambiguous = merge_words(
                words,
                incoming,
                chunk.start_ms,
                policy.settings.gemini_overlap_seconds * 1000,
            )
            if ambiguous:
                uncertain = True
                warnings.append(
                    f"Review the overlap at {chunk.start_ms / 1000:g} seconds. Word alignments differed."
                )
            if language:
                languages.add(language)
            percent = min(
                98, int(98 * (chunk.start_ms + chunk.duration_ms) / duration_ms)
            )
            progress(percent)
    segments = segments_from_words(words)
    return TranscriptResult(
        recording_id=recording_id,
        provider="gemini",
        model=policy.settings.gemini_transcription_model,
        duration_ms=duration_ms,
        processing_seconds=monotonic() - started,
        language=next(iter(languages)) if len(languages) == 1 else None,
        segments=segments,
        text=text if chunk.number == 1 else " ".join(s.text for s in segments),
        warnings=list(dict.fromkeys(warnings)),
        status="needs_review" if uncertain else "completed",
    )
