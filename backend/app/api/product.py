from datetime import datetime
import os
import stat
from threading import RLock
from typing import Literal
from fastapi import APIRouter, Request
from pydantic import Field
from sqlalchemy import func, select
from sqlalchemy.orm import Session
from app.api.decks import Input
from app.api.tasks import zone, timing
from app.api.documents import latest
from app.models import (
    Recording,
    Document,
    Job,
    TranscriptRevision,
    Artifact,
    Deck,
    Card,
    CardReview,
    Task,
    Preference,
    LocalGeneration,
    ProviderUsage,
    Message,
    MindMap,
)
from app.services.retrieval.encoder import ready
from app.services.ai.study import available_local

router = APIRouter(prefix="/api/product")
lock = RLock()


class Preferences(Input):
    ai_provider: Literal["offline", "online", "automatic"]
    transcription_provider: Literal["local", "auto", "gemini"]
    live_transcription_provider: Literal["local", "auto", "gemini"]
    whisper_model: Literal["tiny", "base", "small"]
    whisper_live_model: Literal["tiny", "base"]
    whisper_device: Literal["auto", "cpu", "cuda"]
    app_timezone: str = Field(min_length=1, max_length=100)
    output_language: Literal["English", "Hindi"]
    speech_language: Literal["auto", "en", "hi"]
    gemini_max_requests_per_minute: int | None = Field(None, gt=0)
    gemini_max_requests_per_day: int | None = Field(None, gt=0)
    gemini_max_audio_minutes_per_day: int | None = Field(None, gt=0)
    gemini_max_live_minutes_per_day: int | None = Field(None, gt=0)


def preferences(s):
    return {key: getattr(s, key) for key in Preferences.model_fields}


def apply(s, p):
    for key, value in p.model_dump().items():
        setattr(s, key, value)


def restore(engine, s):
    with Session(engine) as db:
        row = db.get(Preference, "workspace")
        if row:
            apply(s, Preferences.model_validate(row.value))


@router.get("/preferences")
def get_preferences(request: Request):
    return preferences(request.app.state.settings)


@router.put("/preferences")
def set_preferences(body: Preferences, request: Request):
    zone(body.app_timezone)
    state = request.app.state
    with lock:
        with Session(state.engine) as db, db.begin():
            db.merge(Preference(name="workspace", value=body.model_dump()))
        apply(state.settings, body)
    return body


def cached(s, m):
    path = s.model_cache / ("models--Systran--faster-whisper-" + m) / "snapshots"
    return path.is_dir() and any(
        all(
            (p / name).is_file()
            for name in ("model.bin", "tokenizer.json", "config.json")
        )
        for p in path.iterdir()
        if p.is_dir()
    )


@router.get("/runtime")
def runtime(request: Request):
    s = request.app.state.settings
    return dict(
        gemini_model=s.gemini_model,
        gemini_transcription_model=s.gemini_transcription_model,
        gemini_live_model=s.gemini_live_model,
        ollama_model=s.ollama_model,
        ollama_available=available_local(s),
        diarization_enabled=s.enable_diarization,
        whisper={m: cached(s, m) for m in ("tiny", "base", "small")},
        embeddings=ready(s),
        concurrent_cloud=s.gemini_max_concurrent_jobs,
        retries=s.gemini_max_retries,
        live_session_minutes=s.gemini_live_session_minutes,
    )


@router.get("/storage")
def storage(request: Request):
    total = 0
    skipped = 0

    def inaccessible(err):
        nonlocal skipped
        skipped += 1

    for base, dirs, files in os.walk(
        request.app.state.settings.data_dir, onerror=inaccessible
    ):
        accessible = []
        for directory in dirs:
            try:
                info = os.lstat(os.path.join(base, directory))
                if stat.S_ISDIR(info.st_mode) and not (
                    getattr(info, "st_file_attributes", 0)
                    & stat.FILE_ATTRIBUTE_REPARSE_POINT
                ):
                    accessible.append(directory)
            except OSError:
                skipped += 1
        dirs[:] = accessible
        for name in files:
            try:
                info = os.lstat(os.path.join(base, name))
                if stat.S_ISREG(info.st_mode):
                    total += info.st_size
            except OSError:
                skipped += 1
    return dict(bytes=total, skipped=skipped)


@router.get("/study")
def study_collections(request: Request):
    with Session(request.app.state.engine) as db:
        decks = []
        for d in db.scalars(select(Deck).order_by(Deck.id.desc())):
            base = select(func.count(Card.id)).where(Card.deck_id == d.id)
            decks.append(
                dict(
                    id=d.id,
                    name=d.name,
                    total=db.scalar(base),
                    due=db.scalar(
                        base.where((Card.due == None) | (Card.due <= datetime.utcnow()))
                    ),
                    reviewed=db.scalar(
                        base.where(Card.id.in_(select(CardReview.card_id)))
                    ),
                )
            )
        maps = [
            dict(id=i, topic=t, provider=p)
            for i, t, p in db.execute(
                select(
                    MindMap.id,
                    func.json_extract(MindMap.graph, "$.topic"),
                    func.json_extract(MindMap.graph, "$.provider"),
                )
                .where(MindMap.graph.is_not(None))
                .order_by(MindMap.id.desc())
            )
        ]
        return dict(decks=decks, maps=maps)


@router.get("/overview")
def overview(request: Request):
    state = request.app.state
    s = state.settings
    with Session(state.engine) as db:
        rec = db.execute(
            select(
                func.count(Recording.id),
                func.coalesce(func.sum(Recording.duration_ms), 0),
            )
        ).one()
        modes = dict(
            db.execute(
                select(
                    func.json_extract(Recording.media_metadata, "$.mode"), func.count()
                ).group_by(func.json_extract(Recording.media_metadata, "$.mode"))
            ).all()
        )
        processed = 0
        for did in db.scalars(select(Document.id)):
            rev = latest(db, did)
            job = (
                db.get(Job, (rev.info or {}).get("job_id"))
                if rev and (rev.info or {}).get("job_id")
                else None
            )
            processed += int(bool(job and job.state == "completed"))
        upcoming = [
            dict(id=t.id, title=t.title, due_day=t.due_day)
            for t in db.scalars(
                select(Task)
                .where(
                    Task.completed == False,
                    Task.status == "accepted",
                    Task.due_day.is_not(None),
                )
                .order_by(Task.due_day, Task.id)
            )
            if timing(t, s.app_timezone) == "upcoming"
        ]
        return dict(
            recordings=rec[0],
            hours=rec[1] / 3600000,
            documents=processed,
            lectures=modes.get("lecture", 0),
            meetings=modes.get("meeting", 0),
            transcriptions=db.scalar(
                select(func.count(func.distinct(TranscriptRevision.recording_id)))
            ),
            pending=db.scalar(
                select(func.count(Job.id)).where(
                    Job.state.in_(["processing", "queued"])
                )
            ),
            due_cards=db.scalar(
                select(func.count(Card.id)).where(
                    (Card.due == None) | (Card.due <= datetime.utcnow())
                )
            ),
            recent_recordings=[
                dict(id=r.id, title=r.title)
                for r in db.scalars(
                    select(Recording).order_by(Recording.id.desc()).limit(5)
                )
            ],
            recent_materials=[
                dict(id=a.id, title=a.kind, provider=a.provider)
                for a in db.scalars(
                    select(Artifact)
                    .where(Artifact.cache_key.is_not(None))
                    .order_by(Artifact.id.desc())
                    .limit(5)
                )
            ],
            upcoming=upcoming[:5],
            whisper_ready=cached(s, s.whisper_model),
            gemini_configured=bool(s.gemini_api_key.get_secret_value()),
        )


@router.get("/usage")
def usage(request: Request):
    with Session(request.app.state.engine) as db:
        rows = {}

        def count(provider, model, service, meta, seconds=0):
            key = (provider, model, service)
            row = rows.setdefault(
                key,
                dict(
                    provider=provider,
                    model=model,
                    service=service,
                    attempts=0,
                    successes=0,
                    quota_errors=0,
                    audio_minutes=0,
                    sent_minutes=None,
                    latency_seconds=None,
                    input_tokens=None,
                    output_tokens=None,
                ),
            )
            row["attempts"] += 1
            row["successes"] += int(meta.get("status") == "success")
            row["quota_errors"] += int(meta.get("status") == "quota_error")
            row["audio_minutes"] += seconds / 60
            sent = (
                meta.get("sent_seconds")
                if service == "live"
                else (
                    seconds
                    if service == "batch" and meta.get("status") == "success"
                    else None
                )
            )
            if sent is not None:
                row["sent_minutes"] = (row["sent_minutes"] or 0) + sent / 60
            if meta.get("latency_seconds") is not None:
                row["latency_seconds"] = (row["latency_seconds"] or 0) + meta["latency_seconds"]
            for k in ("input_tokens", "output_tokens"):
                val = meta.get(k, meta.get("total_" + k))
                if val is not None:
                    row[k] = (row[k] or 0) + val

        for u in db.scalars(select(ProviderUsage)):
            count("Gemini", u.model, u.service, u.reported_usage or {}, u.audio_seconds)
        for g in db.scalars(select(LocalGeneration)):
            count("Ollama", g.model, "generation", g.usage)
        from app.api.intelligence import usage as existing

        fallbacks = existing(request)["fallbacks"]
        fallbacks["assistant"] = db.scalar(
            select(func.count(Message.id)).where(
                func.json_extract(Message.details, "$.fallback_reason").is_not(None)
            )
        )
        fallbacks["mind_maps"] = db.scalar(
            select(func.count(MindMap.id)).where(
                func.json_extract(MindMap.graph, "$.fallback_reason").is_not(None)
            )
        )
        return dict(models=list(rows.values()), fallbacks=fallbacks)
