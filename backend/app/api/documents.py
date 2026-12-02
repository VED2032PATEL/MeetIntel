import re
from uuid import uuid4
from typing import Literal
from fastapi import APIRouter, Request, HTTPException, Query
from fastapi.concurrency import run_in_threadpool
from sqlalchemy import select, func, text, delete
from sqlalchemy.orm import Session
from app.models import Document, DocumentRevision, Page, Element, Job, Recording
from app.services.documents.extract import inspect, extract, InvalidDocument
from app.services.transcription.errors import TranscriptionError
from app.workers.queue import now

router = APIRouter(prefix="/api/documents")
Format = Literal["pdf", "pptx", "docx", "txt", "md"]


def owned(root, key):
    if not re.fullmatch(r"[a-f0-9]{32}\.(pdf|pptx|docx|txt|md)", key):
        raise InvalidDocument("Unmanaged document path.")
    base = root / "documents"
    path = base / key
    if base.resolve() != base.absolute() or path.resolve() != path.absolute():
        raise InvalidDocument("Unsafe document storage path.")
    return path


def latest(db, did):
    return db.scalar(
        select(DocumentRevision)
        .where(DocumentRevision.document_id == did)
        .order_by(DocumentRevision.number.desc())
        .limit(1)
    )


def require(db, model, key):
    row = db.get(model, key)
    if row is None:
        raise HTTPException(404, "Source unavailable.")
    return row


@router.post("", status_code=201)
async def upload(
    request: Request,
    extension: Format,
    title: str = Query(min_length=1, max_length=200),
    recording_id: int | None = None,
    replace: int | None = None,
    local_only: bool = True,
    ocr: bool = False,
    engine: Literal["lightweight", "docling"] = "lightweight",
):
    state = request.app.state
    if engine == "docling" and extension != "pdf":
        raise HTTPException(422, "Docling mode accepts PDF files.")
    key = uuid4().hex + "." + extension
    path = owned(state.settings.data_dir, key)
    path.parent.mkdir(exist_ok=True)
    size = 0
    try:
        with path.open("xb") as f:
            async for block in request.stream():
                size += len(block)
                if size > state.settings.max_document_size_mb * 1024**2:
                    raise HTTPException(413, "Document exceeds upload limit.")
                await run_in_threadpool(f.write, block)
        if not size or not title.strip():
            raise HTTPException(422, "A title and nonempty file are required.")

        def check():
            with state.worker.resources.acquire():
                return inspect(path, extension)

        total = await run_in_threadpool(check)
        with Session(state.engine) as db, db.begin():
            db.execute(text("BEGIN IMMEDIATE"))
            if recording_id:
                require(db, Recording, recording_id)
            doc = (
                require(db, Document, replace)
                if replace
                else Document(
                    title=title.strip(),
                    recording_id=recording_id,
                    local_only=local_only,
                )
            )
            db.add(doc)
            db.flush()
            prev = latest(db, doc.id)
            rev = DocumentRevision(
                document_id=doc.id, number=prev.number + 1 if prev else 1, file_path=key
            )
            db.add(rev)
            db.flush()
            job = Job(kind="extract", payload={"revision": rev.id})
            db.add(job)
            db.flush()
            rev.info = dict(
                format=extension,
                size=size,
                ocr=ocr,
                engine=engine,
                total_pages=total,
                job_id=job.id,
            )
            return {"id": doc.id, "revision": rev.id, "job_id": job.id}
    except Exception as exc:
        path.unlink(missing_ok=True)
        if isinstance(exc, InvalidDocument):
            raise HTTPException(422, str(exc)) from None
        if isinstance(exc, TimeoutError):
            raise HTTPException(
                409, "Local processing busy. Retry the upload."
            ) from None
        raise


def extract_job(state, job):
    with Session(state.engine) as db:
        rev = db.get(DocumentRevision, job.payload["revision"])
        if not rev:
            raise TranscriptionError("Document was deleted.")
        info = dict(rev.info)
        rid = rev.id
        did = rev.document_id
        path = owned(state.settings.data_dir, rev.file_path)
    # Pages from interrupted attempts are hidden until completion and rebuilt on retry.
    with Session(state.engine) as db, db.begin():
        db.execute(delete(Page).where(Page.revision_id == rid))
    count = 0
    chars = 0
    section = ""
    from app.services.documents.docling_local import pages

    def read_pages():
        info["engine_used"] = info.get("engine", "lightweight")
        fallback = None
        if info["engine_used"] == "docling":
            source = pages(path, state.settings, info["ocr"])
            try:
                first = next(source)
            except (InvalidDocument, StopIteration, ValueError):
                fallback = "Docling unavailable. Used lightweight local extraction."
                info["engine_used"] = "lightweight"
            else:
                yield first
                yield from source
                return
        for number, kind, items, warnings in extract(
            path,
            info["format"],
            info["ocr"],
            state.settings.data_dir / "models/tessdata",
        ):
            yield number, kind, items, warnings + ([fallback] if fallback else [])

    for count, kind, items, warnings in read_pages():
        if not state.worker.queue.progress(
            job, min(98, int(98 * count / max(1, info["total_pages"])))
        ):
            return
        chars += sum(len(v) for _, v in items)
        if chars > 16000000 or count > 10000:
            raise TranscriptionError("Extraction exceeds local processing limits.")
        with Session(state.engine) as db, db.begin():
            page = Page(
                document_id=did,
                revision_id=rid,
                number=count,
                kind=kind,
                info={"warnings": warnings},
            )
            db.add(page)
            db.flush()
            for k, v in items:
                if not v.strip():
                    continue
                if k == "heading":
                    section = v[:250]
                db.add(
                    Element(
                        page_id=page.id, kind=k, text=v, bounds={"section": section}
                    )
                )
    if not count:
        raise TranscriptionError("Document contains no pages or slides.")
    with Session(state.engine) as db, db.begin():
        db.get(DocumentRevision, rid).info = dict(info, pages=count, characters=chars)


def view(db, d):
    rev = latest(db, d.id)
    info = rev.info or {} if rev else {}
    j = db.get(Job, info["job_id"]) if info.get("job_id") else None
    return dict(
        id=d.id,
        title=d.title,
        recording_id=d.recording_id,
        local_only=d.local_only,
        revision=rev.id if rev else None,
        number=rev.number if rev else None,
        **info,
        status=j.state if j else "unavailable",
        progress=j.progress if j else 0,
        error=j.error if j else None,
    )


@router.get("")
def library(request: Request):
    with Session(request.app.state.engine) as db:
        return [
            view(db, d)
            for d in db.scalars(select(Document).order_by(Document.id.desc()))
        ]


@router.get("/{did}/revisions")
def revisions(did: int, request: Request):
    with Session(request.app.state.engine) as db:
        require(db, Document, did)
        return [
            dict(id=r.id, number=r.number, pages=(r.info or {}).get("pages"))
            for r in db.scalars(
                select(DocumentRevision)
                .where(DocumentRevision.document_id == did)
                .order_by(DocumentRevision.number.desc())
            )
        ]


@router.get("/{did}/revisions/{rid}/pages/{number}")
def preview(did: int, rid: int, number: int, request: Request):
    with Session(request.app.state.engine) as db:
        rev = require(db, DocumentRevision, rid)
        if rev.document_id != did:
            raise HTTPException(404, "Revision unavailable.")
        if not rev.info or require(db, Job, rev.info["job_id"]).state != "completed":
            raise HTTPException(409, "Extraction is incomplete.")
        page = db.scalar(
            select(Page).where(
                Page.document_id == did, Page.revision_id == rid, Page.number == number
            )
        )
        if not page:
            raise HTTPException(404, "Page unavailable.")
        return dict(
            id=page.id,
            kind=page.kind,
            number=number,
            pages=rev.info["pages"],
            **(page.info or {}),
            elements=[
                dict(
                    id=e.id,
                    kind=e.kind,
                    text=e.text,
                    section=(e.bounds or {}).get("section"),
                )
                for e in db.scalars(
                    select(Element)
                    .where(Element.page_id == page.id)
                    .order_by(Element.id)
                )
            ],
        )


@router.patch("/{did}")
def attach(
    did: int,
    request: Request,
    recording_id: int | None = None,
    local_only: bool | None = None,
):
    with Session(request.app.state.engine) as db, db.begin():
        doc = require(db, Document, did)
        if local_only is not None:
            doc.local_only = local_only
        else:
            if recording_id:
                require(db, Recording, recording_id)
            doc.recording_id = recording_id
        return {"id": did}


@router.delete("/{did}", status_code=204)
def remove(did: int, request: Request):
    state = request.app.state
    paths = []
    with Session(state.engine) as db, db.begin():
        db.execute(text("BEGIN IMMEDIATE"))
        doc = require(db, Document, did)
        for rev in db.scalars(
            select(DocumentRevision).where(DocumentRevision.document_id == did)
        ):
            if rev.info:
                job = db.get(Job, rev.info["job_id"])
                if job and job.state == "processing":
                    raise HTTPException(409, "Wait for extraction to finish.")
                if job:
                    db.delete(job)
                paths.append(owned(state.settings.data_dir, rev.file_path))
        db.delete(doc)
    for path in paths:
        path.unlink(missing_ok=True)
