import json
import math
import re
from collections import Counter
from typing import Literal
from fastapi import APIRouter, HTTPException, Request
from pydantic import BaseModel, Field
from sqlalchemy import select, func
from sqlalchemy.orm import Session
from app.api.documents import require, latest
from app.services.integrations.sources import display_reference
from app.models import (
    Artifact,
    Document,
    DocumentRevision,
    Recording,
    TranscriptRevision,
    Segment,
    Element,
    Page,
    Job,
    ProviderUsage,
)
from app.services.ai.study import (
    Selection,
    Item,
    pin,
    read_sources,
    validate,
    available_local,
)
from app.services.transcription.errors import TranscriptionError

router = APIRouter(prefix="/api/study")


def outdated(db, a):
    for kind, i, r in a.details["refs"]:
        cls, field = (
            (DocumentRevision, DocumentRevision.document_id)
            if kind == "document"
            else (TranscriptRevision, TranscriptRevision.recording_id)
        )
        if (
            db.scalar(
                select(cls.id).where(field == i).order_by(cls.number.desc()).limit(1)
            )
            != r
        ):
            return True
    return False


@router.post("/generate", status_code=201)
def start(body: Selection, request: Request):
    with Session(request.app.state.engine) as db, db.begin():
        try:
            refs = pin(db, body)
        except TranscriptionError as exc:
            raise HTTPException(422, str(exc)) from None
        job = Job(
            kind="generate", payload={"selection": body.model_dump(), "refs": refs}
        )
        db.add(job)
        db.flush()
        return {"job_id": job.id}


@router.get("/jobs/{jid}")
def status(jid: int, request: Request):
    with Session(request.app.state.engine) as db:
        j = require(db, Job, jid)
        return dict(
            state=j.state,
            progress=j.progress,
            error=j.error,
            artifact_id=(j.payload or {}).get("artifact_id"),
        )


@router.get("/artifacts")
def artifacts(request: Request):
    with Session(request.app.state.engine) as db:
        return [
            dict(
                id=a.id,
                task=a.kind,
                provider=a.provider,
                created_at=a.created_at,
                refs=(a.details or {}).get("refs",[]),
                kinds=sorted({i["kind"] for i in json.loads(a.content)}),
                outdated=outdated(db, a),
            )
            for a in db.scalars(
                select(Artifact)
                .where(Artifact.cache_key.is_not(None))
                .order_by(Artifact.id.desc())
            )
        ]


@router.get("/artifacts/{aid}")
def detail(aid: int, request: Request):
    with Session(request.app.state.engine) as db:
        a = require(db, Artifact, aid)
        if not a.details:
            raise HTTPException(404, "Study artifact unavailable.")
        return dict(
            id=a.id,
            **dict(a.details,links={k:display_reference(db,v) for k,v in a.details.get('links',{}).items()}),
            created_at=a.created_at,
            items=json.loads(a.content),
            outdated=outdated(db, a),
        )


class Edit(BaseModel):
    index: int = Field(ge=0)
    text: str = Field(min_length=1, max_length=12000)
    previous: str


@router.patch("/artifacts/{aid}")
def edit(aid: int, body: Edit, request: Request):
    from sqlalchemy import text

    with Session(request.app.state.engine) as db, db.begin():
        db.execute(text("BEGIN IMMEDIATE"))
        a = require(db, Artifact, aid)
        if not a.details or outdated(db, a):
            raise HTTPException(409, "Regenerate the outdated artifact first.")
        items = json.loads(a.content)
        if body.index >= len(items) or items[body.index]["text"] != body.previous:
            raise HTTPException(409, "Reload the artifact before editing.")
        item = Item.model_validate(dict(items[body.index], text=body.text))
        if item.kind == "quote" and not any(
            body.text in u["text"]
            for k, u in read_sources(db, a.details["refs"]).items()
            if k in item.cites
        ):
            raise HTTPException(422, "Quote must match its cited source.")
        items[body.index].update(item.model_dump())
        a.content = json.dumps(items, ensure_ascii=False)
        a.cache_key = "edited-" + str(a.id)
        a.details = dict(a.details, edited=True)
        return {"id": aid}


@router.put("/recordings/{rid}/privacy")
def privacy(rid: int, local_only: bool, request: Request):
    with Session(request.app.state.engine) as db, db.begin():
        rec = require(db, Recording, rid)
        rec.media_metadata = dict(rec.media_metadata or {}, local_only=local_only)
        return {"local_only": local_only}


@router.post("/providers/{provider}/test")
def probe(provider: Literal["ollama", "gemini"], request: Request):
    state = request.app.state
    s = state.settings
    if provider == "ollama":
        return {"available": available_local(s), "model": s.ollama_model}
    if (
        s.ai_provider == "offline"
        or not s.allow_cloud_processing
        or not s.gemini_free_tier_confirmed
        or not s.gemini_api_key.get_secret_value()
        or s.gemini_model != "gemini-3.5-flash-lite"
    ):
        raise HTTPException(
            409, "Enable an eligible Google project and configure a key first."
        )
    # Explicit metadata-only probe. Use the shared request budget.
    with Session(state.engine) as db:
        from app.models import Permission

        scope = next(
            (
                p
                for p in ("text", "documents")
                if getattr(s, "allow_cloud_" + p)
                and db.scalar(select(Permission.allowed).where(Permission.scope == p))
            ),
            None,
        )
    if (
        not scope
        or not s.gemini_max_requests_per_minute
        or not s.gemini_max_requests_per_day
    ):
        raise HTTPException(409, "Configure generation permission and request budgets.")
    try:
        uid = state.policy.reserve("generation", {scope})
        with state.policy.measure(uid), state.providers.cloud_text.client() as client:
            client.models.get(model=s.gemini_model)
        return {"available": True, "model": s.gemini_model}
    except Exception:
        raise HTTPException(
            409, "Google model access unavailable under current credentials or limits."
        ) from None


@router.get("/usage")
def usage(request: Request):
    with Session(request.app.state.engine) as db:
        totals = {}
        for u in db.scalars(select(ProviderUsage)):
            t = totals.setdefault(
                u.service,
                dict(
                    attempts=0,
                    successes=0,
                    quota_errors=0,
                    audio_seconds=0,
                    input_tokens=None,
                    output_tokens=None,
                    latency_seconds=0,
                ),
            )
            t["attempts"] += 1
            t["audio_seconds"] += u.audio_seconds
            meta = u.reported_usage or {}
            t["successes"] += int(meta.get("status") == "success")
            t["quota_errors"] += int(meta.get("status") == "quota_error")
            t["latency_seconds"] += meta.get("latency_seconds") or 0
            for key in ("input_tokens", "output_tokens"):
                value = meta.get(key, meta.get("total_" + key))
                if value is not None:
                    t[key] = (t[key] or 0) + value
        from app.models import Capture

        fallbacks = {
            "generation": db.scalar(
                select(func.count())
                .select_from(Job)
                .where(Job.kind=="generate",func.json_extract(Job.payload, "$.fallback_reason").is_not(None))
            ),
            "batch": db.scalar(
                select(func.count())
                .select_from(TranscriptRevision)
                .where(
                    TranscriptRevision.note.is_(None),
                    func.json_extract(
                        TranscriptRevision.result_info, "$.fallback_reason"
                    ).is_not(None),
                )
            ),
            "live": db.scalar(
                select(func.count())
                .select_from(Capture)
                .where(func.json_extract(Capture.options, "$.fallback").is_not(None))
            ),
        }
        return {"services": totals, "fallbacks": fallbacks}


@router.get("/associations/{page_id}")
def association(page_id: int, request: Request, semantic: bool = False):
    with Session(request.app.state.engine) as db:
        page = require(db, Page, page_id)
        doc = require(db, Document, page.document_id)
        if not doc.recording_id:
            return None
        rev = db.scalar(
            select(TranscriptRevision)
            .where(TranscriptRevision.recording_id == doc.recording_id)
            .order_by(TranscriptRevision.number.desc())
            .limit(1)
        )
        if not rev:
            return None
        saved = (page.info or {}).get("association")
        if saved and saved["revision"] == rev.id:
            return saved

        def vector(s):
            return Counter(re.findall(r"[\w\u0900-\u097f]+", s.casefold()))

        slide = " ".join(
            db.scalars(select(Element.text).where(Element.page_id == page.id))
        )
        if semantic:
            import os, subprocess
            from app.core.config import ROOT

            model = request.app.state.settings.data_dir / "models/multilingual-MiniLM"
            python = ROOT / ".venv-embeddings/Scripts/python.exe"
            if not python.is_file() or not model.is_dir():
                raise HTTPException(
                    409, "Install the optional offline MiniLM environment and model."
                )
            segments = [
                dict(id=s.id, text=s.text)
                for s in db.scalars(
                    select(Segment).where(Segment.revision_id == rev.id)
                )
            ]
            env = {
                k: v
                for k, v in os.environ.items()
                if k.upper() not in {"HF_TOKEN", "GOOGLE_API_KEY", "GEMINI_API_KEY"}
            }
            env.update(HF_HUB_OFFLINE="1", PYTHONIOENCODING="utf-8")
            try:
                with request.app.state.worker.resources.acquire():
                    p = subprocess.run(
                        [str(python), str(ROOT / "scripts/match_slide.py"), str(model)],
                        env=env,
                        input=json.dumps(dict(slide=slide, segments=segments)),
                        capture_output=True,
                        text=True,
                        encoding="utf-8",
                        timeout=180,
                        check=True,
                    )
                result = json.loads(p.stdout)
                if result:
                    seg = db.get(Segment, result[0])
                    return dict(
                        segment=seg.id,
                        revision=rev.id,
                        start_ms=seg.start_ms,
                        recording_id=doc.recording_id,
                        method="estimated semantic match",
                    )
                return None
            except (subprocess.SubprocessError, ValueError):
                raise HTTPException(
                    409, "Offline semantic matching unavailable."
                ) from None
        target = vector(slide)
        best = None
        score = 0
        for seg in db.scalars(select(Segment).where(Segment.revision_id == rev.id)):
            v = vector(seg.text)
            value = sum(n * v[k] for k, n in target.items()) / max(
                1,
                math.sqrt(
                    sum(n * n for n in v.values()) * sum(n * n for n in target.values())
                ),
            )
            if value > score:
                best = seg
                score = value
        return (
            dict(
                segment=best.id,
                revision=rev.id,
                start_ms=best.start_ms,
                recording_id=doc.recording_id,
                method="estimated word similarity",
            )
            if best
            else None
        )


@router.put("/associations/{page_id}")
def correct(page_id: int, segment: int, request: Request):
    with Session(request.app.state.engine) as db, db.begin():
        page = require(db, Page, page_id)
        doc = require(db, Document, page.document_id)
        seg = require(db, Segment, segment)
        if seg.recording_id != doc.recording_id:
            raise HTTPException(422, "Choose a segment from the attached recording.")
        page.info = dict(
            page.info or {},
            association=dict(
                segment=seg.id,
                revision=seg.revision_id,
                start_ms=seg.start_ms,
                recording_id=seg.recording_id,
                method="manual",
            ),
        )
        return {"saved": True}
