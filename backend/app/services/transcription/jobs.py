from time import monotonic

from sqlalchemy import func, select, update
from sqlalchemy.orm import Session

from app.models import Job, Recording, Segment, Speaker, TranscriptRevision, Word
from app.schemas.transcription import TranscriptionOptions, TranscriptResult
from app.services.ai.policy import PolicyDenied
from app.workers.queue import now
from .errors import Cancelled, CloudUnavailable, TranscriptionError
from .media import storage_directory


def new_job(db, recording, options):
    if options.provider == "cloud" and not options.cloud_consent:
        raise TranscriptionError("Confirm that this recording may be sent to Google.")
    job = Job(
        kind="transcribe", recording_id=recording.id, payload=options.model_dump()
    )
    db.add(job)
    db.flush()
    return job.id


def persist(engine, job, result):
    # A cancellation or newer attempt wins unless this transaction commits first.
    with Session(engine) as db, db.begin():
        count = db.execute(
            update(Job)
            .where(
                Job.id == job.id,
                Job.state == "processing",
                Job.attempts == job.attempts,
                Job.recording_id == result.recording_id,
            )
            .values(state="completed", finished_at=now(), progress=100)
        ).rowcount
        if not count:
            raise Cancelled("The transcription attempt is no longer active.")
        rid = result.recording_id
        number = (
            db.scalar(
                select(func.max(TranscriptRevision.number)).where(
                    TranscriptRevision.recording_id == rid
                )
            )
            or 0
        )
        rev = TranscriptRevision(
            recording_id=rid,
            number=number + 1,
            result_info=result.model_dump(exclude={"segments"}),
        )
        db.add(rev)
        db.flush()
        speakers = {}
        for item in result.segments:
            if item.speaker and item.speaker not in speakers:
                speaker = Speaker(recording_id=rid, name=item.speaker)
                db.add(speaker)
                db.flush()
                speakers[item.speaker] = speaker.id
            segment = Segment(
                recording_id=rid,
                revision_id=rev.id,
                speaker_id=speakers.get(item.speaker),
                text=item.text,
                start_ms=item.start_ms,
                end_ms=item.end_ms,
            )
            db.add(segment)
            db.flush()
            db.add_all(
                Word(
                    segment_id=segment.id,
                    text=w.text,
                    start_ms=w.start_ms,
                    end_ms=w.end_ms,
                )
                for w in item.words
            )


def read_transcript(db, rid, number=None):
    rev = db.scalar(
        select(TranscriptRevision)
        .where(TranscriptRevision.recording_id == rid)
        .where(True if number is None else TranscriptRevision.number == number)
        .order_by(TranscriptRevision.number.desc())
        .limit(1)
    )
    if not rev or not rev.result_info:
        return None
    rows = db.execute(
        select(Segment, Speaker.name)
        .outerjoin(Speaker, Speaker.id == Segment.speaker_id)
        .where(Segment.revision_id == rev.id)
        .order_by(Segment.id)
    ).all()
    words = {}
    for w in db.scalars(
        select(Word)
        .join(Segment)
        .where(Segment.revision_id == rev.id)
        .order_by(Word.id)
    ):
        words.setdefault(w.segment_id, []).append(
            dict(text=w.text, start_ms=w.start_ms, end_ms=w.end_ms)
        )
    segments = [
        dict(
            id=s.id,
            text=s.text,
            start_ms=s.start_ms,
            end_ms=s.end_ms,
            speaker=name,
            words=[dict(w, speaker=name) for w in words.get(s.id, [])],
        )
        for s, name in rows
    ]
    info = dict(rev.result_info)
    if info.get("provider") == "gemini" and "speaker_activity" not in info:
        from .diarization import align
        intervals = [(w["start_ms"], w["end_ms"], s["speaker"]) for s in segments
                     if s["speaker"] for w in s["words"]]
        if intervals:
            _, info["speaker_activity"] = align([], intervals, info["duration_ms"])
    return dict(info, revision=rev.number, segments=segments)


def execute(worker, job, providers):
    with Session(worker.engine) as db:
        recording = db.get(Recording, job.recording_id)
        if recording is None:
            raise Cancelled("Recording was removed.")
        directory = storage_directory(
            providers.policy.settings.data_dir, recording.media_path
        )
        duration = recording.duration_ms
    options = TranscriptionOptions.model_validate(job.payload)
    highest = 0

    def progress(percent):
        nonlocal highest
        highest = max(highest, percent)
        if not worker.queue.progress(job, highest):
            raise Cancelled("Transcription cancelled.")

    source = directory / "playback.wav"
    if not source.is_file():
        raise TranscriptionError("The normalized audio file is missing.")
    start = monotonic()
    progress(1)
    fallback = None
    result = None
    if options.provider != "local":
        try:
            if not options.cloud_consent:
                raise PolicyDenied(
                    "Recording-specific Google audio consent was not granted."
                )
            with Session(worker.engine) as db:
                providers.policy.check(db, "batch", {"audio"})
            result = providers.cloud_batch.recognize(
                source, job.recording_id, duration, options, progress
            )
        except (PolicyDenied, CloudUnavailable) as exc:
            if options.provider == "cloud":
                raise TranscriptionError(str(exc)) from None
            fallback = str(exc)
        except ImportError:
            if options.provider == "cloud":
                raise TranscriptionError(
                    "Install the Google GenAI SDK with scripts/setup.ps1."
                ) from None
            fallback = "The Google GenAI SDK is unavailable."
    if result is None:
        progress(1)
        try:
            result = providers.local_batch.recognize(
                source, job.recording_id, duration, options, progress
            )
        except ImportError:
            raise TranscriptionError(
                "Install local inference with scripts/setup.ps1 -WithAI."
            ) from None
        if fallback:
            result.fallback_reason = " ".join(
                filter(None, [fallback, result.fallback_reason])
            )
    result.processing_seconds = monotonic() - start
    persist(worker.engine, job, TranscriptResult.model_validate(result.model_dump()))
