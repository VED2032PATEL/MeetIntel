from html import escape
from typing import Literal
from fastapi import APIRouter, HTTPException, Request, Query
from fastapi.responses import Response
from pydantic import BaseModel, Field
from sqlalchemy import select, text, delete, func
from sqlalchemy.orm import Session
from app.models import (
    Recording,
    RecordingTag,
    Folder,
    Tag,
    TranscriptRevision,
    Job,
    Capture,
)
from app.services.transcription.jobs import read_transcript
from app.services.transcription.revisions import revise
from .recordings import find_recording, public_recording

router = APIRouter(prefix="/api")


class Organization(BaseModel):
    title: str = Field(min_length=1, max_length=200)
    folder: str = Field(default="", max_length=100)
    tags: list[str] = Field(default_factory=list, max_length=50)
    favourite: bool


@router.put("/recordings/{rid}/organization")
def organize(rid: int, body: Organization, request: Request):
    def named(model, name):
        row = db.scalar(select(model).where(model.name == name))
        if row is None:
            row = model(name=name)
            db.add(row)
            db.flush()
        return row

    with Session(request.app.state.engine) as db, db.begin():
        db.execute(text("BEGIN IMMEDIATE"))
        row = find_recording(db, rid)
        if not body.title.strip() or any(len(t.strip()) > 100 for t in body.tags):
            raise HTTPException(422, "Enter a title and tags of up to 100 characters.")
        row.title = body.title.strip()
        row.favourite = body.favourite
        row.folder_id = (
            named(Folder, body.folder.strip()).id if body.folder.strip() else None
        )
        db.execute(delete(RecordingTag).where(RecordingTag.recording_id == rid))
        for tag in sorted({t.strip() for t in body.tags if t.strip()}):
            db.add(RecordingTag(recording_id=rid, tag_id=named(Tag, tag).id))
    return {"saved": True}


@router.get("/catalog")
def catalog(
    request: Request,
    offset: int = Query(0, ge=0),
    limit: int = Query(100, ge=1, le=200),
):
    with Session(request.app.state.engine) as db:
        rows = list(
            db.scalars(
                select(Recording)
                .order_by(Recording.id.desc())
                .offset(offset)
                .limit(limit)
            )
        )
        ids = [r.id for r in rows]
        tags = {}
        for rid, name in db.execute(
            select(RecordingTag.recording_id, Tag.name)
            .join(Tag)
            .where(RecordingTag.recording_id.in_(ids))
            .order_by(Tag.name)
        ):
            tags.setdefault(rid, []).append(name)
        latest = {}
        rev = TranscriptRevision
        summaries = (
            select(
                rev.recording_id,
                func.json_extract(rev.result_info, "$.language"),
                func.json_extract(rev.result_info, "$.provider"),
            )
            .where(rev.recording_id.in_(ids))
            .order_by(rev.number)
        )
        for rid, language, provider in db.execute(summaries):
            latest[rid] = {"language": language, "provider": provider}
        grants = {
            rid
            for rid, body in db.execute(
                select(Job.recording_id, Job.payload).where(Job.recording_id.in_(ids))
            )
            if body and body.get("cloud_consent")
        }
        grants.update(
            db.scalars(
                select(Capture.recording_id).where(
                    Capture.recording_id.in_(ids), Capture.cloud_started
                )
            )
        )
        return [
            dict(
                public_recording(r),
                folder=db.get(Folder, r.folder_id).name if r.folder_id else "",
                favourite=r.favourite,
                tags=tags.get(r.id, []),
                cloud_authorized=r.id in grants,
                language=latest.get(r.id, {}).get("language"),
                provider=latest.get(r.id, {}).get("provider"),
            )
            for r in rows
        ]


class SpeakerOptions(BaseModel):
    revision: int
    count: int | None = Field(None, ge=1, le=100)


@router.post("/recordings/{rid}/diarization")
def diarize(rid: int, options: SpeakerOptions, request: Request):
    state = request.app.state
    with Session(state.engine) as db, db.begin():
        db.execute(text("BEGIN IMMEDIATE"))
        tr = read_transcript(db, rid)
        if not tr or tr["revision"] != options.revision:
            raise HTTPException(409, "Select the latest completed transcript.")
        if (
            tr["provider"] == "gemini"
            and tr["segments"]
            and all(s["speaker"] for s in tr["segments"])
        ):
            return {
                "message": "This transcript already contains Gemini speaker labels."
            }
        if not state.settings.enable_diarization:
            raise HTTPException(
                409, "Enable local diarization after installing Community-1."
            )
        if db.scalar(
            select(Job.id).where(
                Job.recording_id == rid, Job.state.in_(("queued", "processing"))
            )
        ):
            raise HTTPException(409, "Another job is active for this recording.")
        job = Job(kind="diarize", recording_id=rid, payload=options.model_dump())
        db.add(job)
        db.flush()
        return {"id": job.id}


class Edit(BaseModel):
    id: int
    text: str = Field(min_length=1, max_length=100000)
    speaker: str | None = Field(default=None, max_length=100)


class RenameSpeaker(BaseModel):
    revision: int
    old: str = Field(min_length=1, max_length=100)
    name: str = Field(min_length=1, max_length=100)


@router.post("/recordings/{rid}/speakers/rename")
def rename_speaker(rid: int, body: RenameSpeaker, request: Request):
    with Session(request.app.state.engine) as db, db.begin():
        db.execute(text("BEGIN IMMEDIATE"))
        tr = read_transcript(db, rid)
        if not tr or tr["revision"] != body.revision:
            raise HTTPException(409, "Reload the latest transcript.")
        name = body.name.strip()
        activity = tr.get("speaker_activity", {})
        names = {s["speaker"] for s in tr["segments"]} | set(
            activity.get("intervals", {})
        )
        if not name or body.old not in names or name in names:
            raise HTTPException(
                422, "Choose an existing speaker and a new distinct name."
            )
        edits = {
            s["id"]: {"speaker": name}
            for s in tr["segments"]
            if s["speaker"] == body.old
        }
        for key in ("intervals", "speaking_ms"):
            if body.old in activity.get(key, {}):
                activity[key][name] = activity[key].pop(body.old)
        return {
            "revision": revise(
                db,
                rid,
                body.revision,
                edits,
                "Speaker renamed",
                {"speaker_activity": activity} if activity else {},
            )
        }


class Changes(BaseModel):
    revision: int
    edits: list[Edit] = Field(min_length=1)


@router.post("/recordings/{rid}/revisions")
def save(rid: int, body: Changes, request: Request):
    changes = {
        e.id: dict(text=e.text.strip(), speaker=(e.speaker or "").strip() or None)
        for e in body.edits
    }
    if len(changes) != len(body.edits) or any(not e["text"] for e in changes.values()):
        raise HTTPException(422, "Enter nonempty text once per segment.")
    with Session(request.app.state.engine) as db, db.begin():
        db.execute(text("BEGIN IMMEDIATE"))
        return {"revision": revise(db, rid, body.revision, changes, "Manual edit")}


@router.get("/recordings/{rid}/revisions")
def history(rid: int, request: Request):
    with Session(request.app.state.engine) as db:
        find_recording(db, rid)
        return [
            dict(
                number=r.number,
                note=r.note or "Machine transcription",
                created_at=r.created_at,
            )
            for r in db.scalars(
                select(TranscriptRevision)
                .where(TranscriptRevision.recording_id == rid)
                .order_by(TranscriptRevision.number.desc())
            )
        ]


@router.get("/recordings/{rid}/revisions/{number}")
def previous(rid: int, number: int, request: Request):
    with Session(request.app.state.engine) as db:
        tr = read_transcript(db, rid, number)
        if not tr:
            raise HTTPException(404, "Revision unavailable.")
        return tr


def subtitles(segments, fmt):
    def stamp(ms):
        seconds, ms = divmod(ms, 1000)
        minutes, seconds = divmod(seconds, 60)
        hours, minutes = divmod(minutes, 60)
        sep = "," if fmt == "srt" else "."
        return f"{hours:02}:{minutes:02}:{seconds:02}{sep}{ms:03}"

    lines = ["WEBVTT", ""] if fmt == "vtt" else []
    for s in segments:
        if s["end_ms"] <= s["start_ms"]:
            raise ValueError("A segment has no timed interval.")
        content = " ".join(
            ((s["speaker"] + ": " if s["speaker"] else "") + s["text"]).split()
        )
        start, end = stamp(s["start_ms"]), stamp(s["end_ms"])
        if fmt == "txt":
            lines.append(f"[{start} – {end}] {content}")
        else:
            if fmt == "srt":
                lines.append(str(len(lines) // 4 + 1))
            lines.extend([f"{start} --> {end}", escape(content, quote=False), ""])
    return "\n".join(lines) + "\n"


@router.get("/recordings/{rid}/subtitles/{fmt}")
def export(
    rid: int,
    fmt: Literal["vtt", "srt", "txt"],
    request: Request,
    revision: int | None = None,
):
    with Session(request.app.state.engine) as db:
        tr = read_transcript(db, rid, revision)
        if not tr or tr["status"] != "completed" or not tr["segments"]:
            raise HTTPException(409, "A complete timestamped transcript is required.")
        try:
            content = subtitles(tr["segments"], fmt)
        except ValueError as exc:
            raise HTTPException(409, str(exc)) from None
        return Response(
            content,
            media_type="text/vtt" if fmt == "vtt" else "text/plain",
            headers={
                "Content-Disposition": f'attachment; filename="recording-{rid}-r{tr["revision"]}.{fmt}"'
            },
        )
