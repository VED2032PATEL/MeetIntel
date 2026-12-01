import platform
from importlib.util import find_spec
from typing import Literal

from fastapi import APIRouter, HTTPException, Request
from sqlalchemy import func, select, text
from sqlalchemy.dialects.sqlite import insert
from sqlalchemy.orm import Session
from sqlalchemy.exc import IntegrityError

from app.models import Document, Job, Permission, Recording
from app.schemas.workspace import Grant, JobView
from app.services.ai.policy import SCOPES

router = APIRouter(prefix="/api")


@router.get("/health")
def health(request: Request):
    state = request.app.state
    with state.engine.connect() as conn:
        conn.execute(text("SELECT 1"))
    if not state.worker.thread.is_alive():
        raise HTTPException(503, "Processing worker is offline.")
    return {"status": "ok", "version": "0.1.0"}


@router.get("/diagnostics")
def diagnostics(request: Request):
    state = request.app.state
    s = state.settings
    with Session(state.engine) as db:
        grants = set(db.scalars(select(Permission.scope).where(Permission.allowed.is_(True))))
        return {
            "mode": s.ai_provider, "python": platform.python_version(),
            "sqlite": db.scalar(text("SELECT sqlite_version()")),
            "journal": db.scalar(text("PRAGMA journal_mode")),
            "revision": db.scalar(text("SELECT version_num FROM alembic_version")),
            "foreign_keys": bool(db.scalar(text("PRAGMA foreign_keys"))),
            "worker_online": state.worker.thread.is_alive(), "local_slots": s.max_concurrent_ai_jobs,
            "cloud_enabled": s.allow_cloud_processing, "free_tier_confirmed": s.gemini_free_tier_confirmed,
            "key_configured": bool(s.gemini_api_key.get_secret_value()),
            "permissions": {scope: {"enabled": getattr(s, f"allow_cloud_{scope}"), "granted": scope in grants}
                            for scope in SCOPES},
            "whisper_installed": find_spec("faster_whisper") is not None,
        }


@router.put("/permissions/{scope}")
def consent(scope: Literal["text", "audio", "live_audio", "documents"], grant: Grant, request: Request):
    with request.app.state.engine.begin() as conn:
        query = insert(Permission).values(scope=scope, allowed=grant.allowed)
        conn.execute(query.on_conflict_do_update(index_elements=["scope"], set_={"allowed": grant.allowed}))
    return {"scope": scope, "granted": grant.allowed}


@router.get("/library/{kind}")
def library(kind: Literal["recordings", "documents"], request: Request):
    table = Recording if kind == "recordings" else Document
    with Session(request.app.state.engine) as db:
        items = db.execute(select(table.id, table.title, table.created_at, table.favourite)
                           .order_by(table.id.desc()).limit(100)).mappings().all()
        return {"total": db.scalar(select(func.count(table.id))), "items": items}


@router.get("/jobs", response_model=list[JobView])
def jobs(request: Request):
    with Session(request.app.state.engine) as db:
        return db.scalars(select(Job).order_by(Job.id.desc()).limit(50)).all()


@router.post("/jobs/database-check", status_code=201)
def check_database(request: Request):
    return {"id": request.app.state.worker.queue.submit("database_check", {})}


@router.post("/jobs/{job_id}/{action}")
def change_job(job_id: int, action: Literal["retry", "cancel"], request: Request):
    queue = request.app.state.worker.queue
    try:
        changed = queue.retry(job_id) if action == "retry" else queue.cancel(job_id)
    except IntegrityError:
        raise HTTPException(409, "Another transcription is already active.") from None
    if not changed:
        raise HTTPException(409, "The job is missing or its current state prevents this action.")
    return {"id": job_id}
