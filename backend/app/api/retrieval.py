import json
import re

from fastapi import APIRouter, HTTPException, Request
from pydantic import BaseModel, Field
from sqlalchemy import select, func, text
from sqlalchemy.orm import Session
from app.models import (
    Passage,
    Job,
    IndexFlag,
    Folder,
    Conversation,
    Message,
    MindMap,
    Artifact,
)
from app.api.documents import require
from app.api.intelligence import outdated
from app.services.retrieval.index import current_snapshot
from app.services.retrieval.encoder import ready, VERSION
from app.services.retrieval.search import Search, Scope, retrieve, scope_ids, pack
from app.services.retrieval.assistant import Permissions, Graph, answer, make_map
from app.services.transcription.errors import TranscriptionError

router = APIRouter(prefix="/api/knowledge")


def schedule(state, manual=False):
    with Session(state.engine) as db, db.begin():
        db.execute(text("BEGIN IMMEDIATE"))
        active = db.scalar(
            select(Job).where(
                Job.kind == "reindex", Job.state.in_(["queued", "processing"])
            )
        )
        if active:
            return active.id
        if not manual:
            dirty = db.scalar(select(IndexFlag.dirty))
            if not dirty and (
                not ready(state.settings)
                or not db.scalar(
                    select(Passage.id)
                    .where(Passage.encoded.is_distinct_from(VERSION))
                    .limit(1)
                )
            ):
                return
            last = db.scalar(
                select(Job)
                .where(Job.kind == "reindex")
                .order_by(Job.id.desc())
                .limit(1)
            )
            if (
                not dirty
                and last
                and last.state in {"failed", "cancelled", "interrupted"}
            ):
                return
        job = Job(kind="reindex", payload={"rebuild": manual})
        db.add(job)
        db.flush()
        return job.id


@router.post("/reindex")
def reindex(request: Request):
    return {"job_id": schedule(request.app.state, True)}


@router.get("/status")
def status(request: Request):
    state = request.app.state
    with Session(state.engine) as db:
        j = db.scalar(
            select(Job).where(Job.kind == "reindex").order_by(Job.id.desc()).limit(1)
        )
        return dict(
            model=VERSION,
            available=ready(state.settings),
            passages=db.scalar(select(func.count()).select_from(Passage)),
            encoded=db.scalar(
                select(func.count())
                .select_from(Passage)
                .where(Passage.encoded == VERSION)
            ),
            job=dict(state=j.state, progress=j.progress, error=j.error) if j else None,
            folders=[dict(id=f.id, name=f.name) for f in db.scalars(select(Folder))],
        )


def search(state, body):
    try:
        return retrieve(state, body)
    except (ValueError, ImportError) as exc:
        raise HTTPException(
            409,
            (
                "Local embedding dependencies unavailable."
                if isinstance(exc, ImportError)
                else str(exc)
            ),
        ) from None


@router.post("/search")
def find(body: Search, request: Request):
    return search(request.app.state, body)


class NewChat(BaseModel):
    scope: Scope = Field(default_factory=Scope)
    title: str = Field("Source questions", min_length=1, max_length=100)


@router.post("/chats", status_code=201)
def new_chat(body: NewChat, request: Request):
    with Session(request.app.state.engine) as db, db.begin():
        chat = Conversation(title=body.title, scope=body.scope.model_dump())
        db.add(chat)
        db.flush()
        return {"id": chat.id}


@router.get("/chats")
def chats(request: Request):
    with Session(request.app.state.engine) as db:
        return [
            dict(id=c.id, title=c.title, scope=c.scope)
            for c in db.scalars(
                select(Conversation)
                .where(Conversation.scope.is_not(None))
                .order_by(Conversation.id.desc())
            )
        ]


@router.get("/chats/{cid}")
def history(cid: int, request: Request):
    with Session(request.app.state.engine) as db:
        c = require(db, Conversation, cid)
        return dict(
            id=c.id,
            title=c.title,
            scope=c.scope,
            messages=[
                dict(id=m.id, role=m.role, text=m.content, **(m.details or {}))
                for m in db.scalars(
                    select(Message)
                    .where(Message.conversation_id == cid)
                    .order_by(Message.id)
                )
            ],
        )


@router.delete("/chats/{cid}", status_code=204)
def erase(cid: int, request: Request):
    with Session(request.app.state.engine) as db, db.begin():
        db.delete(require(db, Conversation, cid))


class Question(Permissions):
    question: str = Field(min_length=1, max_length=1000)
    mode: str = "hybrid"


@router.post("/chats/{cid}/ask")
def ask(cid: int, body: Question, request: Request):
    state = request.app.state
    with Session(state.engine) as db:
        scope = Scope.model_validate(require(db, Conversation, cid).scope or {})
        previous = db.scalar(
            select(Message.content)
            .where(Message.conversation_id == cid, Message.role == "user")
            .order_by(Message.id.desc())
            .limit(1)
        )
    query = body.question
    if previous and re.search(
        r"(?:\b(?:it|that|they|those|this|them)\b|इसका|उसका|इसके|उसके|इसे|उसे)",
        query,
        re.IGNORECASE,
    ):
        query = (previous + " " + query)[-2000:]
    try:
        with state.worker.resources.acquire():
            results = retrieve(
                state,
                Search(
                    query=query,
                    mode=body.mode,
                    scope=scope,
                    top_k=5,
                    min_score=0.48,
                    kinds=["document", "transcript"],
                ),
                locked=True,
            )
            result = answer(state, scope, body, body.question, results["results"])
            result["retrieval_mode"] = results["mode"]
    except (ValueError, TranscriptionError, ImportError) as exc:
        raise HTTPException(422, str(exc)) from None
    with Session(state.engine) as db, db.begin():
        require(db, Conversation, cid)
        db.add(Message(conversation_id=cid, role="user", content=body.question))
        db.flush()
        db.add(
            Message(
                conversation_id=cid,
                role="assistant",
                content=result["text"],
                details={k: v for k, v in result.items() if k != "text"},
            )
        )
    return result


class MapInput(Permissions):
    scope: Scope
    chapter_artifact: int | None = None
    chapter_index: int | None = None


@router.post("/maps", status_code=201)
def create_map(body: MapInput, request: Request):
    state = request.app.state
    with state.worker.resources.acquire():
        with current_snapshot(state.engine) as db:
            try:
                allowed = scope_ids(db, body.scope)
            except ValueError as exc:
                raise HTTPException(409, str(exc)) from None
            keys = None
            if body.chapter_artifact is not None:
                artifact = require(db, Artifact, body.chapter_artifact)
                if not artifact.details or outdated(db, artifact):
                    raise HTTPException(409, "Regenerate the outdated chapter first.")
                items = json.loads(artifact.content)
                i = body.chapter_index
                if (
                    i is None
                    or not 0 <= i < len(items)
                    or items[i]["kind"] != "chapter"
                ):
                    raise HTTPException(422, "Choose a chapter.")
                keys = set(items[i]["cites"])
            groups = {}
            matched = set()
            for row in db.execute(
                select(Passage.id, Passage.key, Passage.locator)
                .where(Passage.kind.in_(["transcript", "document"]))
                .order_by(Passage.id)
            ):
                if keys is not None and row.key not in keys:
                    continue
                owner = tuple(row.locator["refs"][0][:2])
                if owner in allowed:
                    groups.setdefault(owner, []).append(row.id)
                    if keys:
                        matched.add(row.key)
            if keys and matched != keys:
                raise HTTPException(422, "Include every chapter source.")
            if keys is None and allowed - set(groups):
                raise HTTPException(
                    422,
                    "Some selected sources have no current transcript or extracted text. Select processed sources or finish processing first.",
                )
            if len(groups) > 10:
                raise HTTPException(422, "Narrow the map to ten sources.")
            hits = []
            for group in groups.values():
                slots = min(len(group), max(1, 12 // len(groups)))
                for n in range(slots):
                    row = db.get(
                        Passage, group[round(n * (len(group) - 1) / max(1, slots - 1))]
                    )
                    hits.append(pack(row, row.text[:600], 1.0))
        try:
            graph = make_map(state, body.scope, body, hits)
            graph["total_passages"] = sum(map(len, groups.values()))
        except (ValueError, TranscriptionError) as exc:
            raise HTTPException(422, str(exc)) from None
    with Session(state.engine) as db, db.begin():
        a = Artifact(
            kind="mind_map",
            provider=graph["provider"],
            model=graph["model"],
            content=graph["topic"],
            details={
                "refs": [
                    list(r) for r in sorted({tuple(r) for h in hits for r in h["refs"]})
                ]
            },
        )
        db.add(a)
        db.flush()
        graph.update(
            chapter_artifact=body.chapter_artifact, chapter_index=body.chapter_index
        )
        m = MindMap(artifact_id=a.id, mermaid="", graph=graph)
        db.add(m)
        db.flush()
        return dict(id=m.id, **graph)


@router.get("/maps")
def maps(request: Request):
    with Session(request.app.state.engine) as db:
        return [
            dict(
                id=m.id,
                topic=m.graph["topic"],
                scope=m.graph["scope"],
                provider=m.graph["provider"],
                outdated=outdated(db, db.get(Artifact, m.artifact_id)),
            )
            for m in db.scalars(
                select(MindMap)
                .where(MindMap.graph.is_not(None))
                .order_by(MindMap.id.desc())
            )
        ]


@router.delete("/maps/{mid}", status_code=204)
def delete_map(mid: int, request: Request):
    with Session(request.app.state.engine) as db, db.begin():
        item = require(db, MindMap, mid)
        db.delete(require(db, Artifact, item.artifact_id))


@router.get("/maps/{mid}")
def map_detail(mid: int, request: Request):
    with Session(request.app.state.engine) as db:
        m = require(db, MindMap, mid)
        return dict(
            id=mid, **m.graph, outdated=outdated(db, db.get(Artifact, m.artifact_id))
        )


class Rename(BaseModel):
    node: str
    previous: str
    label: str = Field(min_length=1, max_length=70)


@router.patch("/maps/{mid}")
def rename(mid: int, body: Rename, request: Request):
    with Session(request.app.state.engine) as db, db.begin():
        db.execute(text("BEGIN IMMEDIATE"))
        m = require(db, MindMap, mid)
        g = dict(m.graph)
        nodes = [dict(n) for n in g["nodes"]]
        node = next((n for n in nodes if n["id"] == body.node), None)
        if not node or node["label"] != body.previous:
            raise HTTPException(409, "Reload the current map before editing.")
        if not body.label.strip():
            raise HTTPException(422, "Enter a node label.")
        node["label"] = body.label.strip()
        g["nodes"] = nodes
        Graph.model_validate(g)
        m.graph = g
        return dict(id=mid, **g)
