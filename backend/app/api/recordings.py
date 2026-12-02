import shutil
import tempfile
from pathlib import Path
from typing import Annotated, Literal
from uuid import uuid4

from fastapi import APIRouter, HTTPException, Query, Request
from fastapi.concurrency import run_in_threadpool
from fastapi.responses import FileResponse
from sqlalchemy import select, text
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.models import Capture, Job, ProviderFile, Recording
from app.schemas.transcription import TranscriptionOptions
from app.schemas.workspace import JobView
from app.services.transcription.jobs import new_job, read_transcript
from app.services.transcription.media import (
    InvalidMedia,
    normalize,
    storage_directory,
    owner_marker,
    rename_managed,
)

router = APIRouter(prefix="/api")


class UploadOptions(TranscriptionOptions):
    extension: Literal["mp3", "wav", "m4a", "flac", "ogg", "webm", "mp4", "mkv", "mov"]
    title: str = Query(min_length=1, max_length=200)
    mode: Literal["lecture", "meeting", "general"] = "general"
    transcribe: bool = True
    capture_id: str | None = Query(None, pattern=r"^[a-f0-9]{32}$")


def find_recording(db, rid):
    row = db.get(Recording, rid)
    if row is None:
        raise HTTPException(404, "Recording not found.")
    return row


def public_recording(row):
    return dict(
        id=row.id,
        title=row.title,
        duration_ms=row.duration_ms,
        size_bytes=row.size_bytes,
        created_at=row.created_at,
        metadata=row.media_metadata or {},
        playback_available=bool(row.media_path),
    )


@router.post("/recordings", status_code=201)
async def upload(request: Request, options: Annotated[UploadOptions, Query()]):
    state = request.app.state
    cap = state.settings.max_upload_size_mb * 1024**2
    if options.provider == "cloud" and options.transcribe and not options.cloud_consent:
        raise HTTPException(422, "Confirm Google audio processing for this recording.")
    if not options.title.strip():
        raise HTTPException(422, "Enter a recording title.")
    if (
        request.headers.get("content-length", "").isdigit()
        and int(request.headers["content-length"]) > cap
    ):
        raise HTTPException(413, "Recording exceeds the configured upload limit.")
    key = uuid4().hex
    destination = storage_directory(state.settings.data_dir, key)
    destination.parent.mkdir(parents=True, exist_ok=True)
    size = 0
    with tempfile.TemporaryDirectory(dir=destination.parent, prefix=".upload-") as tmp:
        fingerprint = owner_marker(state.engine)
        (Path(tmp) / ".meetintel-owner").write_text(fingerprint)
        staged = Path(tmp) / key
        staged.mkdir()
        (staged / ".meetintel-owner").write_text(fingerprint)
        source = staged / ("source." + options.extension)
        with source.open("xb") as out:
            async for block in request.stream():
                size += len(block)
                if size > cap:
                    raise HTTPException(
                        413, "Recording exceeds the configured upload limit."
                    )
                if block:
                    await run_in_threadpool(out.write, block)
        if not size:
            raise HTTPException(422, "The file is empty.")
        try:

            def convert():
                with state.worker.resources.acquire():
                    return normalize(
                        source,
                        staged / "playback.wav",
                        options.extension,
                        state.settings.max_recording_seconds,
                    )

            duration, metadata = await run_in_threadpool(convert)
        except InvalidMedia as exc:
            raise HTTPException(422, str(exc)) from None
        published = False
        try:
            with Session(state.engine) as db, db.begin():
                row = Recording(
                    title=options.title.strip(),
                    media_path=key,
                    mime_type="audio/wav",
                    duration_ms=duration,
                    size_bytes=size,
                    media_metadata=dict(
                        metadata, mode=options.mode, extension=options.extension
                    ),
                )
                db.add(row)
                db.flush()
                rid = row.id
                if options.capture_id:
                    capture = db.get(Capture, options.capture_id)
                    if not capture:
                        raise HTTPException(404, "Unknown live capture.")
                    if capture.recording_id:
                        original_id = capture.recording_id
                        db.delete(row)
                        return {"id": original_id, "job_id": None}
                    capture.recording_id = rid
                config = TranscriptionOptions.model_validate(
                    options.model_dump(include=set(TranscriptionOptions.model_fields))
                )
                job_id = new_job(db, row, config) if options.transcribe else None
                rename_managed(staged, destination)
                published = True
        except BaseException:
            if published:
                shutil.rmtree(destination)
            raise
    return {"id": rid, "job_id": job_id}


@router.get("/recordings")
def recordings(
    request: Request,
    offset: int = Query(0, ge=0),
    limit: int = Query(100, ge=1, le=100),
):
    with Session(request.app.state.engine) as db:
        return [
            public_recording(r)
            for r in db.scalars(
                select(Recording)
                .order_by(Recording.id.desc())
                .offset(offset)
                .limit(limit)
            )
        ]


@router.get("/recordings/{rid}")
def details(rid: int, request: Request):
    with Session(request.app.state.engine) as db:
        item = public_recording(find_recording(db, rid))
        jobs = db.scalars(
            select(Job).where(Job.recording_id == rid).order_by(Job.id.desc()).limit(10)
        )
        return dict(
            item,
            jobs=[JobView.model_validate(j) for j in jobs],
            transcript=read_transcript(db, rid),
        )


@router.get("/recordings/{rid}/transcript")
def transcript(rid: int, request: Request):
    with Session(request.app.state.engine) as db:
        find_recording(db, rid)
        return read_transcript(db, rid)


@router.post("/recordings/{rid}/transcriptions", status_code=201)
def start_transcription(rid: int, options: TranscriptionOptions, request: Request):
    if options.provider == "cloud" and not options.cloud_consent:
        raise HTTPException(422, "Confirm Google audio processing for this recording.")
    try:
        with Session(request.app.state.engine) as db, db.begin():
            row = find_recording(db, rid)
            if not row.media_path:
                raise HTTPException(409, "Recording has no normalized audio.")
            return {"id": new_job(db, row, options)}
    except IntegrityError:
        raise HTTPException(
            409, "A transcription is already active for this recording."
        ) from None


@router.get("/jobs/{job_id}", response_model=JobView)
def job_status(job_id: int, request: Request):
    with Session(request.app.state.engine) as db:
        row = db.get(Job, job_id)
        if not row:
            raise HTTPException(404, "Job not found.")
        return row


@router.get("/recordings/{rid}/playback")
def playback(rid: int, request: Request):
    with Session(request.app.state.engine) as db:
        row = find_recording(db, rid)
        try:
            path = (
                storage_directory(request.app.state.settings.data_dir, row.media_path)
                / "playback.wav"
            )
        except InvalidMedia:
            raise HTTPException(404, "Playback unavailable.") from None
        if not path.is_file() or path.resolve().parent != path.parent:
            raise HTTPException(404, "Playback unavailable.")
        if "," in request.headers.get("range", ""):
            raise HTTPException(
                416,
                "Use a single byte range.",
                headers={"Content-Range": f"bytes */{path.stat().st_size}"},
            )
        return FileResponse(
            path, media_type="audio/wav", headers={"Cache-Control": "private, no-store"}
        )


@router.delete("/recordings/{rid}", status_code=204)
def delete(rid: int, request: Request):
    root = request.app.state.settings.data_dir
    tomb = original = None
    try:
        with Session(request.app.state.engine) as db, db.begin():
            db.execute(text("BEGIN IMMEDIATE"))
            row = find_recording(db, rid)
            active = db.scalar(
                select(Job.id).where(
                    Job.recording_id == rid, Job.state.in_(("queued", "processing"))
                )
            )
            if active:
                raise HTTPException(
                    409,
                    "Cancel the active transcription before deleting this recording.",
                )
            if row.media_path:
                try:
                    original = storage_directory(root, row.media_path)
                except InvalidMedia:
                    original = (
                        None  # Legacy paths are never removed from the filesystem.
                    )
                if original and original.exists():
                    tomb = original.with_name(".delete-" + original.name)
                    rename_managed(original, tomb)
            db.delete(row)
    except BaseException:
        if tomb and tomb.exists() and not original.exists():
            rename_managed(tomb, original)
        raise
    if tomb:
        shutil.rmtree(tomb)


@router.get("/provider-files")
def pending_cleanup(request: Request):
    with Session(request.app.state.engine) as db:
        return [
            dict(id=r.id, recording_id=r.recording_id, created_at=r.created_at)
            for r in db.scalars(
                select(ProviderFile)
                .where(
                    ~select(Job.id)
                    .where(
                        Job.recording_id == ProviderFile.recording_id,
                        Job.state == "processing",
                    )
                    .exists()
                )
                .order_by(ProviderFile.id)
            )
        ]


@router.post("/provider-files/{file_id}/delete", status_code=204)
def retry_cleanup(file_id: int, request: Request):
    state = request.app.state
    s = state.settings
    if s.ai_provider == "offline" or not (
        s.allow_cloud_processing
        and s.gemini_free_tier_confirmed
        and s.gemini_api_key.get_secret_value()
    ):
        raise HTTPException(
            409,
            "Enable the configured free-tier Google project to retry file deletion.",
        )
    with Session(state.engine) as db, db.begin():
        row = db.get(ProviderFile, file_id)
        if not row:
            raise HTTPException(404, "No pending cleanup record.")
        try:
            with state.providers.cloud_batch.client() as client:
                client.files.delete(name=row.remote_name)
        except Exception as exc:
            if getattr(exc, "code", None) != 404:
                raise HTTPException(
                    502, "Google file deletion failed. Check project access and retry."
                ) from None
        db.delete(row)
