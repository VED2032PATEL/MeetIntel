import hashlib
import json
from itertools import islice
from contextlib import contextmanager
from sqlalchemy import select, delete, text, update
from sqlalchemy.orm import Session, defer
from app.models import (
    Recording,
    Document,
    TranscriptRevision,
    DocumentRevision,
    Element,
    Segment,
    Page,
    Artifact,
    Job,
    RecordingTag,
    DocumentTag,
    Tag,
    Passage,
    PassageVector,
    IndexFlag,
)
from app.services.retrieval.encoder import Encoder, VERSION, ready


def corpus(db):
    current = {}
    for cls, rev_cls, owner, tag_cls, prefix in [
        (
            Recording,
            TranscriptRevision,
            TranscriptRevision.recording_id,
            RecordingTag,
            "r",
        ),
        (Document, DocumentRevision, DocumentRevision.document_id, DocumentTag, "d"),
    ]:
        for entity in db.scalars(select(cls)):
            rid = entity.id
            rev = db.scalar(
                select(rev_cls)
                .where(owner == rid)
                .order_by(rev_cls.number.desc())
                .limit(1)
            )
            revision = rev.id if rev else 0
            kind = "recording" if prefix == "r" else "document"
            current[kind, rid] = revision
            refs = [[kind, rid, revision]]
            loc = dict(
                refs=refs,
                recording_id=rid if prefix == "r" else entity.recording_id,
                document_id=rid if prefix == "d" else None,
                revision_id=revision,
                revision_number=rev.number if rev else None,
                folder_id=entity.folder_id,
            )
            yield f"{prefix}{rid}", "title", entity.title, entity.title, loc
            field = tag_cls.recording_id if prefix == "r" else tag_cls.document_id
            for tag in db.scalars(select(Tag).join(tag_cls).where(field == rid)):
                yield f"{prefix}{rid}tag{tag.id}", "tag", entity.title, tag.name, loc
            if not rev:
                continue
            if prefix == "r":
                for seg in db.scalars(
                    select(Segment).where(Segment.revision_id == revision)
                ):
                    yield f"T{seg.id}", "transcript", entity.title, seg.text, dict(
                        loc, start_ms=seg.start_ms, segment_id=seg.id
                    )
            elif (
                rev.info
                and (j := db.get(Job, rev.info["job_id"]))
                and j.state == "completed"
            ):
                for page, e in db.execute(
                    select(Page, Element)
                    .join(Element)
                    .where(Page.revision_id == revision)
                ):
                    yield f"D{e.id}", "document", entity.title, e.text, dict(
                        loc,
                        page_number=page.number,
                        page_kind=page.kind,
                        element_id=e.id,
                    )
    for art in db.scalars(select(Artifact).where(Artifact.cache_key.is_not(None))):
        details = art.details or {}
        refs = details.get("refs", [])
        if not refs or any(current.get((k, i)) != r for k, i, r in refs):
            continue
        for n, item in enumerate(json.loads(art.content)):
            if item["kind"] not in {
                "summary",
                "short_summary",
                "detailed_summary",
                "executive_summary",
                "extractive_summary",
                "notes",
                "revision_note",
                "concept",
                "definition",
                "takeaway",
                "chapter",
            }:
                continue
            source = details["links"][item["cites"][0]]
            entity = (
                db.get(Document, source["document_id"])
                if source.get("document_id")
                else db.get(Recording, source["recording_id"])
            )
            if entity:
                revision_number = None
                if source.get("transcript_revision_id"):
                    revision_number = db.get(
                        TranscriptRevision, source["transcript_revision_id"]
                    ).number
                yield f"A{art.id}.{n}", item["kind"], entity.title, item["text"], dict(
                    source,
                    refs=refs,
                    artifact_id=art.id,
                    revision_number=revision_number,
                    folder_id=entity.folder_id,
                    revision_id=source.get("document_revision_id")
                    or source.get("transcript_revision_id"),
                )


def sync(engine):
    with Session(engine) as db, db.begin():
        if not db.scalar(select(IndexFlag.dirty)):
            return
    with Session(engine) as db, db.begin():
        db.execute(text("BEGIN IMMEDIATE"))
        flag = db.get(IndexFlag, 1)
        if not flag.dirty:
            return
        previous = {
            p.key: p for p in db.scalars(select(Passage).options(defer(Passage.text)))
        }
        for key, kind, title, value, loc in corpus(db):
            if not value.strip():
                continue
            digest = hashlib.sha256(value.encode()).hexdigest()
            row = previous.pop(key, None)
            if not row:
                db.add(
                    Passage(
                        key=key,
                        kind=kind,
                        title=title,
                        text=value,
                        locator=loc,
                        fingerprint=digest,
                    )
                )
                continue
            if digest != row.fingerprint:
                db.execute(
                    delete(PassageVector).where(PassageVector.passage_id == row.id)
                )
                row.text = value
                row.fingerprint = digest
                row.encoded = None
            row.locator = loc
            row.title = title
            row.kind = kind
        for row in previous.values():
            db.delete(row)
        flag.dirty = False


@contextmanager
def current_snapshot(engine):
    # Pin the owner rows and index to the same SQLite WAL snapshot.
    while True:
        sync(engine)
        with Session(engine) as db:
            db.execute(text("BEGIN"))
            if not db.scalar(select(IndexFlag.dirty)):
                yield db
                return


def encode_pending(state, encoder, progress=lambda p: True):
    sync(state.engine)
    with Session(state.engine) as db:
        todo = list(
            db.scalars(
                select(Passage.id).where(Passage.encoded.is_distinct_from(VERSION))
            )
        )
    for n, pid in enumerate(todo):
        if not progress(int(98 * n / max(1, len(todo)))):
            return
        with Session(state.engine) as db:
            p = db.get(Passage, pid)
            if not p:
                continue
            digest, value = p.fingerprint, p.text
        windows = iter(encoder.windows(value))
        parts = []
        while group := list(islice(windows, 8)):
            vectors = encoder.encode([ids for a, b, ids in group])
            for (a, b, _), v in zip(group, vectors):
                parts.append(
                    PassageVector(
                        passage_id=pid,
                        part=len(parts),
                        start=a,
                        end=b,
                        vector=v.tobytes(),
                    )
                )
        with Session(state.engine) as db, db.begin():
            db.execute(text("BEGIN IMMEDIATE"))
            p = db.get(Passage, pid)
            if p and p.fingerprint == digest:
                db.execute(delete(PassageVector).where(PassageVector.passage_id == pid))
                db.add_all(parts)
                p.encoded = VERSION


def index_job(state, job):
    if (job.payload or {}).get("rebuild"):
        with state.engine.begin() as conn:
            conn.execute(update(IndexFlag).values(dirty=True))
            conn.execute(update(Passage).values(encoded=None))
    sync(state.engine)
    if ready(state.settings):
        encode_pending(
            state,
            Encoder(state.settings),
            lambda p: state.worker.queue.progress(job, p),
        )
