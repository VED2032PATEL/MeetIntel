"""Relational storage. SQLite enforces ownership through composite foreign keys."""
from sqlalchemy import (
    Boolean, CheckConstraint, Column, DateTime, Float, ForeignKey,
    ForeignKeyConstraint, Index, Integer, JSON, LargeBinary, String,
    Text, UniqueConstraint, event, func, text,
)
from sqlalchemy.orm import DeclarativeBase


class Base(DeclarativeBase):
    pass


class Row:
    id = Column(Integer, primary_key=True)
    created_at = Column(DateTime, nullable=False, server_default=func.current_timestamp())


def parent(table, *, optional=False, ondelete="CASCADE"):
    return Column(Integer, ForeignKey(f"{table}.id", ondelete=ondelete), nullable=optional, index=True)


def label():
    return Column(String, nullable=False)


def body():
    return Column(Text, nullable=False)


class Folder(Row, Base):
    __tablename__ = "folders"
    name = Column(String, nullable=False, unique=True)


class Recording(Row, Base):
    __tablename__ = "recordings"
    title = label()
    media_path = Column(Text)
    mime_type = Column(String)
    duration_ms = Column(Integer)
    size_bytes = Column(Integer)
    media_metadata = Column(JSON)
    folder_id = parent("folders", optional=True, ondelete="SET NULL")
    favourite = Column(Boolean, nullable=False, server_default="0")


class Speaker(Row, Base):
    __tablename__ = "speakers"
    recording_id = parent("recordings")
    name = label()
    __table_args__ = (UniqueConstraint("id", "recording_id"),)


class TranscriptRevision(Row, Base):
    __tablename__ = "transcript_revisions"
    recording_id = parent("recordings")
    number = Column(Integer, nullable=False)
    note = Column(Text)
    result_info = Column(JSON)
    __table_args__ = (UniqueConstraint("recording_id", "number"), UniqueConstraint("id", "recording_id"))


class Segment(Row, Base):
    __tablename__ = "segments"
    recording_id = Column(Integer, nullable=False)
    revision_id = Column(Integer, nullable=False, index=True)
    speaker_id = Column(Integer)
    start_ms = Column(Integer, nullable=False)
    end_ms = Column(Integer, nullable=False)
    text = body()
    __table_args__ = (
        ForeignKeyConstraint(["revision_id", "recording_id"], ["transcript_revisions.id", "transcript_revisions.recording_id"], ondelete="CASCADE"),
        ForeignKeyConstraint(["speaker_id", "recording_id"], ["speakers.id", "speakers.recording_id"]),
        UniqueConstraint("id", "revision_id", "recording_id"),
        CheckConstraint("start_ms >= 0 AND end_ms >= start_ms"),
        Index("ix_segment_timeline", "revision_id", "start_ms"),
    )


class Word(Row, Base):
    __tablename__ = "words"
    segment_id = parent("segments")
    text = body()
    start_ms = Column(Integer, nullable=False)
    end_ms = Column(Integer, nullable=False)
    __table_args__ = (CheckConstraint("start_ms >= 0 AND end_ms >= start_ms"),)


class LiveSession(Row, Base):
    __tablename__ = "live_sessions"
    recording_id = parent("recordings")
    provider = label()
    ended_at = Column(DateTime)


class Capture(Base):
    __tablename__ = "captures"
    id = Column(String, primary_key=True)
    status = label()
    options = Column(JSON, nullable=False)
    cloud_started = Column(Boolean, nullable=False, server_default="0")
    ended_at = Column(DateTime)
    samples = Column(Integer, nullable=False, server_default="0")
    recording_id = parent("recordings", optional=True)
    created_at = Column(DateTime, nullable=False, server_default=func.current_timestamp())


class Document(Row, Base):
    __tablename__ = "documents"
    local_only = Column(Boolean, nullable=False, server_default="1")
    recording_id = parent("recordings", optional=True, ondelete="SET NULL")
    folder_id = parent("folders", optional=True, ondelete="SET NULL")
    title = label()
    favourite = Column(Boolean, nullable=False, server_default="0")


class DocumentRevision(Row, Base):
    __tablename__ = "document_revisions"
    info = Column(JSON)
    document_id = parent("documents")
    number = Column(Integer, nullable=False)
    file_path = body()
    __table_args__ = (UniqueConstraint("document_id", "number"), UniqueConstraint("id", "document_id"))


class Page(Row, Base):
    __tablename__ = "document_pages"
    info = Column(JSON)
    document_id = Column(Integer, nullable=False)
    revision_id = Column(Integer, nullable=False)
    number = Column(Integer, nullable=False)
    kind = label()
    __table_args__ = (
        ForeignKeyConstraint(["revision_id", "document_id"], ["document_revisions.id", "document_revisions.document_id"], ondelete="CASCADE"),
        UniqueConstraint("revision_id", "number"),
        UniqueConstraint("document_id", "revision_id", "number"),
        CheckConstraint("number > 0 AND kind IN ('page','slide')"),
    )


class Element(Row, Base):
    __tablename__ = "document_elements"
    page_id = parent("document_pages")
    kind = label()
    text = body()
    bounds = Column(JSON)


class Source(Row, Base):
    __tablename__ = "source_references"
    recording_id = Column(Integer)
    transcript_revision_id = Column(Integer)
    segment_id = Column(Integer, index=True)
    document_id = Column(Integer)
    document_revision_id = Column(Integer)
    page_number = Column(Integer)
    __table_args__ = (
        CheckConstraint(
            "(recording_id IS NOT NULL AND transcript_revision_id IS NOT NULL AND segment_id IS NOT NULL"
            " AND document_id IS NULL AND document_revision_id IS NULL AND page_number IS NULL) OR "
            "(recording_id IS NULL AND transcript_revision_id IS NULL AND segment_id IS NULL"
            " AND document_id IS NOT NULL AND document_revision_id IS NOT NULL AND page_number IS NOT NULL)"
        ),
        ForeignKeyConstraint(["segment_id", "transcript_revision_id", "recording_id"],
                             ["segments.id", "segments.revision_id", "segments.recording_id"], ondelete="CASCADE"),
        ForeignKeyConstraint(["document_id", "document_revision_id", "page_number"],
                             ["document_pages.document_id", "document_pages.revision_id", "document_pages.number"], ondelete="CASCADE"),
        Index("ix_source_page", "document_id", "document_revision_id", "page_number"),
    )


class Artifact(Row, Base):
    __tablename__ = "artifacts"
    details = Column(JSON)
    cache_key = Column(String, index=True)
    kind = label()
    content = body()
    provider = label()
    model = label()


class ArtifactSource(Base):
    __tablename__ = "artifact_sources"
    artifact_id = Column(ForeignKey("artifacts.id", ondelete="CASCADE"), primary_key=True)
    source_id = Column(ForeignKey("source_references.id", ondelete="CASCADE"), primary_key=True, index=True)


class MindMap(Row, Base):
    __tablename__ = "mind_maps"
    graph = Column(JSON)
    artifact_id = parent("artifacts")
    mermaid = body()


class Deck(Row, Base):
    __tablename__ = "decks"
    __table_args__ = (Index("ux_decks_uid","uid",unique=True),)
    name = label()
    uid = Column(String)
    tags = Column(JSON)


class Card(Row, Base):
    __tablename__ = "cards"
    deck_id = parent("decks")
    artifact_id = parent("artifacts", optional=True, ondelete="SET NULL")
    front = body()
    back = body()
    uid = Column(String)
    origin = Column(String)
    question_key = Column(String)
    details = Column(JSON)
    due = Column(DateTime)
    __table_args__ = (Index("ux_cards_uid","uid",unique=True),Index("ux_card_origin","deck_id","origin",unique=True),Index("ux_card_question","deck_id","question_key",unique=True))

class CardReview(Row, Base):
    __tablename__ = "card_reviews"
    card_id = parent("cards")
    outcome = label()
    due = Column(DateTime, nullable=False)

class LocalGeneration(Row, Base):
    __tablename__ = "local_generations"
    model = label()
    usage = Column(JSON, nullable=False)


class Preference(Base):
    __tablename__ = "preferences"
    name = Column(String, primary_key=True)
    value = Column(JSON, nullable=False)

class SuggestionReceipt(Base):
    __tablename__ = "suggestion_receipts"
    key = Column(String, primary_key=True)


class ActionItem(Row, Base):
    __tablename__ = "action_items"
    artifact_id = parent("artifacts", optional=True, ondelete="SET NULL")
    title = label()
    owner = Column(String)
    deadline = Column(DateTime)
    completed = Column(Boolean, nullable=False, server_default="0")


class CalendarEvent(Row, Base):
    __tablename__ = "calendar_events"
    action_id = parent("action_items", optional=True, ondelete="SET NULL")
    title = label()
    starts_at = Column(DateTime, nullable=False)
    ends_at = Column(DateTime)


class Task(Row, Base):
    __tablename__ = "tasks"
    __table_args__ = (Index("ux_tasks_uid","uid",unique=True),)
    uid = Column(String)
    details = Column(JSON)
    due_day = Column(String, index=True)
    status = Column(String, nullable=False, server_default="accepted")
    action_id = parent("action_items", optional=True, ondelete="SET NULL")
    title = label()
    due_at = Column(DateTime)
    completed = Column(Boolean, nullable=False, server_default="0")


class Conversation(Row, Base):
    __tablename__ = "conversations"
    scope = Column(JSON)
    title = label()


class Message(Row, Base):
    __tablename__ = "messages"
    details = Column(JSON)
    conversation_id = parent("conversations")
    artifact_id = parent("artifacts", optional=True, ondelete="SET NULL")
    role = label()
    content = body()


class Tag(Row, Base):
    __tablename__ = "tags"
    name = Column(String, unique=True, nullable=False)


class RecordingTag(Base):
    __tablename__ = "recording_tags"
    recording_id = Column(ForeignKey("recordings.id", ondelete="CASCADE"), primary_key=True)
    tag_id = Column(ForeignKey("tags.id", ondelete="CASCADE"), primary_key=True)


class DocumentTag(Base):
    __tablename__ = "document_tags"
    document_id = Column(ForeignKey("documents.id", ondelete="CASCADE"), primary_key=True)
    tag_id = Column(ForeignKey("tags.id", ondelete="CASCADE"), primary_key=True)


class SearchEntry(Row, Base):
    __tablename__ = "search_entries"
    source_id = parent("source_references")
    text = body()
    embedding = Column(LargeBinary)
    embedding_model = Column(String)


class SourceSequence(Base):
    """Retain source identities after deletion for saved scopes and citations."""
    __tablename__ = "source_sequences"
    name = Column(String, primary_key=True)
    last_id = Column(Integer, nullable=False)


def assign_source_id(mapper, connection, target):
    if target.id is None:
        target.id = connection.execute(
            text("UPDATE source_sequences SET last_id=last_id+1 WHERE name=:table RETURNING last_id"),
            {"table": mapper.local_table.name},
        ).scalar_one()


for source_class in (Recording, Document, Folder):
    event.listen(source_class, "before_insert", assign_source_id)


class Passage(Row, Base):
    __tablename__ = "passages"
    key = Column(String,unique=True,nullable=False)
    title = label()
    text = body()
    kind = label()
    locator = Column(JSON,nullable=False)
    fingerprint = label()
    encoded = Column(String)

class PassageVector(Base):
    __tablename__ = "passage_vectors"
    passage_id = Column(Integer,ForeignKey("passages.id",ondelete="CASCADE"),primary_key=True)
    part = Column(Integer,primary_key=True)
    start = Column(Integer,nullable=False)
    end = Column(Integer,nullable=False)
    vector = Column(LargeBinary,nullable=False)

class IndexFlag(Base):
    __tablename__ = "retrieval_state"
    id = Column(Integer,primary_key=True)
    dirty = Column(Boolean,nullable=False)

class ProviderUsage(Row, Base):
    __tablename__ = "provider_usage"
    service = label()
    model = label()
    audio_seconds = Column(Float, nullable=False, server_default="0")
    reported_usage = Column(JSON)


class ProviderFile(Row, Base):
    __tablename__ = "provider_files"
    recording_id = Column(Integer, ForeignKey("recordings.id", ondelete="SET NULL"))
    remote_name = Column(String, nullable=False, unique=True)


class GenerationPart(Base):
    __tablename__ = "generation_parts"
    job_id = Column(Integer, ForeignKey("jobs.id",ondelete="CASCADE"),primary_key=True)
    digest = Column(String,primary_key=True)
    content = Column(JSON,nullable=False)


class Evaluation(Row, Base):
    __tablename__ = "evaluations"
    model = label()
    dataset = label()
    metric = label()
    value = Column(Float, nullable=False)
    parameters = Column(JSON)


class Permission(Row, Base):
    __tablename__ = "privacy_permissions"
    scope = Column(String, unique=True, nullable=False)
    allowed = Column(Boolean, nullable=False, server_default="0")
    __table_args__ = (CheckConstraint("scope IN ('text','audio','live_audio','documents')"),)


class Job(Row, Base):
    __tablename__ = "jobs"
    recording_id = parent("recordings", optional=True)
    kind = label()
    payload = Column(JSON, nullable=False)
    state = Column(String, nullable=False, server_default="queued")
    progress = Column(Integer, nullable=False, server_default="0")
    attempts = Column(Integer, nullable=False, server_default="0")
    max_attempts = Column(Integer, nullable=False, server_default="3")
    error = Column(Text)
    started_at = Column(DateTime)
    finished_at = Column(DateTime)
    __table_args__ = (
        CheckConstraint("state IN ('queued','processing','completed','failed','interrupted','cancelled')"),
        CheckConstraint("progress BETWEEN 0 AND 100"),
        CheckConstraint("attempts >= 0 AND max_attempts > 0 AND attempts <= max_attempts"),
        Index("ix_job_queue", "state", "id"),
        Index("uq_active_transcription", "recording_id", unique=True,
              sqlite_where=text("kind='transcribe' AND state IN ('queued','processing')")),
    )
