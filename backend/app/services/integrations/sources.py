"""Resolve immutable source snapshots for navigation, including deleted owners."""

from sqlalchemy import select
from app.models import Document, DocumentRevision, Recording, TranscriptRevision, Page


def display_reference(db, ref):
    value = dict(ref)
    if ref.get("document_id"):
        owner = db.get(Document, ref["document_id"])
        rid = ref.get("document_revision_id") or ref.get("revision_id")
        page = db.scalar(
            select(Page).where(
                Page.document_id == ref["document_id"],
                Page.revision_id == rid,
                Page.number == ref["page_number"],
            )
        )
        value.update(
            available=bool(owner and page),
            document_revision_id=rid,
            page_kind=page.kind if page else ref.get("page_kind", "page"),
        )
    else:
        owner = db.get(Recording, ref["recording_id"])
        rid = ref.get("transcript_revision_id") or ref.get("revision_id")
        rev = db.get(TranscriptRevision, rid) if rid else None
        value.update(
            available=bool(owner and rev and rev.recording_id == ref["recording_id"]),
            revision_number=rev.number if rev else None,
        )
    value.setdefault("title", owner.title if owner else "Removed source")
    return value
