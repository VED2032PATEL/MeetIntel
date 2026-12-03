import unicodedata
from typing import Literal
from pydantic import BaseModel, Field
from sqlalchemy import func, select, text
from sqlalchemy.orm import Session
from app.models import Recording, Document, Passage, PassageVector
from .encoder import Encoder, VERSION, ready
from .index import sync, encode_pending, current_snapshot

STOP = set(
    "the a an is are was were to at and of in how what when who where which does do did for from me about है हैं का के की कब क्या में से और".split()
)


class Scope(BaseModel):
    recordings: list[int] = Field(default_factory=list, max_length=100)
    documents: list[int] = Field(default_factory=list, max_length=100)
    folder_id: int | None = None
    attached: bool = False


class Search(BaseModel):
    query: str = Field(min_length=1, max_length=2000)
    scope: Scope = Field(default_factory=Scope)
    mode: Literal["keyword", "semantic", "hybrid"] = "hybrid"
    kinds: list[str] = Field(default_factory=list, max_length=24)
    top_k: int = Field(8, ge=1, le=50)
    min_score: float = Field(0.24, ge=0, le=1)


def scope_ids(db, scope):
    explicit = bool(scope.recordings or scope.documents)
    result = set()
    for model, kind, ids in [
        (Recording, "recording", scope.recordings),
        (Document, "document", scope.documents),
    ]:
        missing = set(ids)
        for entity in db.scalars(select(model)):
            missing.discard(entity.id)
            attached = (
                model is Document
                and scope.attached
                and entity.recording_id in scope.recordings
            )
            if explicit and entity.id not in ids and not attached:
                continue
            if scope.folder_id is not None and entity.folder_id != scope.folder_id:
                continue
            result.add((kind, entity.id))
        if missing:
            raise ValueError(
                "A selected source was removed. Choose a new source scope."
            )
    return result


def words(value):
    value = unicodedata.normalize("NFKC", value).casefold()
    # Match the letter, number and combining-mark categories used by FTS5.
    return "".join(
        c if unicodedata.category(c)[0] in "LNM" else " " for c in value
    ).split()


def pack(row, excerpt, score):
    return dict(
        id=row.key,
        kind=row.kind,
        title=row.title,
        excerpt=excerpt,
        score=round(score, 5),
        **row.locator
    )


def retrieve(state, req, encoder=None, locked=False):
    if not req.query.strip():
        raise ValueError("Enter a search question.")
    sync(state.engine)
    notice = None
    mode = req.mode
    if mode != "keyword" and not ready(state.settings) and encoder is None:
        if mode == "semantic":
            raise ValueError("Install the local multilingual embedding model first.")
        mode = "keyword"
        notice = "Embeddings unavailable. Showing keyword matches."
    if mode != "keyword" and not locked:
        with state.worker.resources.acquire():
            return retrieve(state, req, encoder, True)
    if mode != "keyword":
        encoder = encoder or Encoder(state.settings)
        encode_pending(state, encoder)
    terms = list(dict.fromkeys(w for w in words(req.query) if w not in STOP))[:64]
    with current_snapshot(state.engine) as db:
        allowed = scope_ids(db, req.scope)
        metadata = select(
            Passage.id, Passage.key, Passage.kind, Passage.title, Passage.locator
        )
        if req.kinds:
            metadata = metadata.where(Passage.kind.in_(req.kinds))
        rows = {
            r.id: r
            for r in db.execute(metadata)
            if all((k, i) in allowed for k, i, _ in r.locator["refs"])
        }
        keyword = []
        semantic = []
        strength = {}
        snippets = {}
        if mode != "semantic" and terms:
            fts = db.scalar(
                text("SELECT count(*) FROM sqlite_master WHERE name='passage_fts'")
            )
            if fts:
                ranked = db.execute(
                    text(
                        "SELECT rowid,text FROM passage_fts WHERE passage_fts MATCH :q ORDER BY bm25(passage_fts),rowid"
                    ),
                    {"q": " OR ".join('"' + t + '"' for t in terms)},
                )
            else:
                ranked = db.execute(
                    select(Passage.id, Passage.text).execution_options(yield_per=128)
                )
            for pid, value in ranked:
                if pid not in rows:
                    continue
                hits = set(terms) & set(words(value))
                if not hits:
                    continue
                strength[pid] = len(hits) / len(terms)
                pos = min(
                    (value.casefold().find(t) for t in hits if t in value.casefold()),
                    default=0,
                )
                snippets[pid] = (max(0, pos - 100), 600)
                keyword.append(pid)
            if not fts:
                keyword.sort(key=lambda i: (-strength[i], i))
        if mode != "keyword":
            import numpy as np

            windows = [ids for _, _, ids in encoder.windows(req.query)]
            if not windows:
                raise ValueError("Enter a question with searchable text.")
            query = encoder.encode(windows).mean(axis=0)
            query /= max(float(np.linalg.norm(query)), 1e-12)
            scores = {}
            stream = db.scalars(
                select(PassageVector)
                .join(Passage)
                .where(Passage.encoded == VERSION)
                .execution_options(yield_per=256)
            ).partitions(256)
            for batch in stream:
                keep = [v for v in batch if v.passage_id in rows]
                if not keep:
                    continue
                sims = (
                    np.stack([np.frombuffer(v.vector, dtype="<f4") for v in keep])
                    @ query
                )
                for v, sim in zip(keep, sims):
                    pid = v.passage_id
                    if sim >= req.min_score and sim > scores.get(pid, -1):
                        scores[pid] = float(sim)
                        snippets[pid] = (v.start, min(v.end - v.start, 800))
            semantic = sorted(scores, key=lambda i: (-scores[i], i))
            for pid, score in scores.items():
                strength[pid] = max(score, strength.get(pid, 0))
        ranks = {}
        for listing in [keyword, semantic]:
            for rank, pid in enumerate(listing, 1):
                ranks[pid] = ranks.get(pid, 0) + 1 / (60 + rank)
        output = []
        seen = set()
        for pid in sorted(ranks, key=lambda p: (-ranks[p], p)):
            if strength[pid] < req.min_score:
                continue
            row = rows[pid]
            offset, size = snippets[pid]
            excerpt = db.scalar(
                select(func.substr(Passage.text, offset + 1, size)).where(
                    Passage.id == pid
                )
            )
            fingerprint = (
                tuple(tuple(v) for v in row.locator["refs"]),
                " ".join(excerpt.casefold().split()),
            )
            if fingerprint in seen:
                continue
            seen.add(fingerprint)
            output.append(pack(row, excerpt, strength[pid]))
            if len(output) == req.top_k:
                break
        return dict(
            results=output,
            mode=mode,
            notice=notice,
            embedding_model=VERSION if mode != "keyword" else None,
        )
