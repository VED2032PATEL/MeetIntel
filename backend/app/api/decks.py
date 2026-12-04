import hashlib
import json
import re
import time
import unicodedata
from datetime import datetime, timedelta
from uuid import uuid4
from typing import Literal
from fastapi import APIRouter, HTTPException, Request
from pydantic import BaseModel, Field, ConfigDict, field_validator
from sqlalchemy import select, text
from sqlalchemy.orm import Session
from app.models import (
    Deck,
    Card,
    CardReview,
    Artifact,
    Recording,
    Document,
    Page,
    TranscriptRevision,
)
from app.api.documents import require
from app.api.intelligence import outdated
from app.services.exports.productivity import deck_export
from app.services.integrations.sources import display_reference

router = APIRouter(prefix="/api/decks")


class Input(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True, extra="forbid")


class Tags(Input):
    tags: list[str] = Field(default_factory=list, max_length=30)

    @field_validator("tags")
    @classmethod
    def validate_tags(cls, values):
        tags = list(
            dict.fromkeys(re.sub(r"\s+", "_", v.strip()) for v in values if v.strip())
        )
        if any(not re.fullmatch(r"[\w\u0900-\u097F:-]{1,64}", t) for t in tags):
            raise ValueError("Use short plain-text tags.")
        return tags


class DeckInput(Tags):
    name: str = Field(min_length=1, max_length=160)


class CardInput(Tags):
    front: str = Field(min_length=1, max_length=4000)
    back: str = Field(min_length=1, max_length=12000)
    explanation: str = Field("", max_length=8000)


class Pick(Input):
    artifact_id: int
    indices: list[int] = Field(min_length=1, max_length=500)


class Review(Input):
    outcome: Literal["known", "review"]
    previous_reviews: int = Field(ge=0)


def touch(details):
    return max(int(time.time()), (details or {}).get("modified", 0) + 1)


def question_key(question):
    normalized = " ".join(unicodedata.normalize("NFKC", question).casefold().split())
    return hashlib.sha256(normalized.encode()).hexdigest()


def references(db, artifact, item):
    refs = []
    for key in dict.fromkeys(item["cites"]):
        src = artifact.details["links"][key].copy()
        if src.get("document_id"):
            obj = require(db, Document, src["document_id"])
            page = db.scalar(
                select(Page).where(
                    Page.revision_id == src["document_revision_id"],
                    Page.number == src["page_number"],
                )
            )
            src["page_kind"] = page.kind if page else "page"
        else:
            obj = require(db, Recording, src["recording_id"])
            src["revision_number"] = require(
                db, TranscriptRevision, src["transcript_revision_id"]
            ).number
        refs.append(dict(src, title=obj.title))
    return refs


def show_card(db, c, history):
    details = dict(c.details or {})
    details["sources"] = [display_reference(db, r) for r in details.get("sources", [])]
    return dict(
        id=c.id,
        front=c.front,
        back=c.back,
        **details,
        due=c.due,
        review_count=len(history),
        history=[dict(outcome=r.outcome, at=r.created_at, due=r.due) for r in history],
        ready=c.due is None or c.due <= datetime.utcnow(),
    )


def show_deck(db, d):
    cards = list(db.scalars(select(Card).where(Card.deck_id == d.id).order_by(Card.id)))
    reviews = {}
    for r in db.scalars(
        select(CardReview)
        .join(Card)
        .where(Card.deck_id == d.id)
        .order_by(CardReview.id.desc())
    ):
        reviews.setdefault(r.card_id, []).append(r)
    return dict(
        id=d.id,
        name=d.name,
        tags=d.tags or [],
        cards=[show_card(db, c, reviews.get(c.id, [])) for c in cards],
    )


@router.get("")
def decks(request: Request):
    with Session(request.app.state.engine) as db:
        return [
            show_deck(db, d) for d in db.scalars(select(Deck).order_by(Deck.id.desc()))
        ]


@router.post("", status_code=201)
def create(body: DeckInput, request: Request):
    with Session(request.app.state.engine) as db, db.begin():
        d = Deck(**body.model_dump(), uid=uuid4().hex)
        db.add(d)
        db.flush()
        return show_deck(db, d)


@router.patch("/{did}")
def rename(did: int, body: DeckInput, request: Request):
    with Session(request.app.state.engine) as db, db.begin():
        db.execute(text("BEGIN IMMEDIATE"))
        d = require(db, Deck, did)
        if d.tags != body.tags:
            for c in db.scalars(select(Card).where(Card.deck_id == did)):
                c.details = dict(c.details or {}, modified=touch(c.details))
        d.name = body.name
        d.tags = body.tags
        return show_deck(db, d)


@router.post("/{did}/cards")
def import_cards(did: int, body: Pick, request: Request):
    with Session(request.app.state.engine) as db, db.begin():
        db.execute(text("BEGIN IMMEDIATE"))
        require(db, Deck, did)
        a = require(db, Artifact, body.artifact_id)
        if not a.cache_key or outdated(db, a):
            raise HTTPException(409, "Choose a current study artifact.")
        items = json.loads(a.content)
        added = 0
        for i in dict.fromkeys(body.indices):
            if (
                i < 0
                or i >= len(items)
                or items[i]["kind"] != "flashcard"
                or not items[i].get("answer")
            ):
                raise HTTPException(422, "Choose generated flashcards with answers.")
            item = items[i]
            key = question_key(item["text"])
            origin = f"{a.id}/{i}"
            if db.scalar(
                select(Card.id).where(
                    Card.deck_id == did,
                    (Card.origin == origin) | (Card.question_key == key),
                )
            ):
                continue
            c = Card(
                deck_id=did,
                artifact_id=a.id,
                uid=uuid4().hex,
                origin=origin,
                question_key=key,
                front=item["text"],
                back=item["answer"],
                details=dict(
                    explanation=item.get("explanation", ""),
                    sources=references(db, a, item),
                    tags=[],
                    modified=touch(None),
                ),
            )
            db.add(c)
            db.flush()
            added += 1
        return {"added": added}


class SourcedCard(CardInput):
    source_key: str
    revision_id: int


@router.post("/{did}/cards/manual", status_code=201)
def manual(did: int, body: SourcedCard, request: Request):
    from app.services.retrieval.index import corpus

    with Session(request.app.state.engine) as db, db.begin():
        db.execute(text("BEGIN IMMEDIATE"))
        require(db, Deck, did)
        ref = next(
            (
                dict(loc, title=title)
                for key, kind, title, _, loc in corpus(db)
                if key == body.source_key
                and kind in {"transcript", "document"}
                and loc["revision_id"] == body.revision_id
            ),
            None,
        )
        if not ref:
            raise HTTPException(409, "Choose a current source passage.")
        ref[
            (
                "document_revision_id"
                if ref.get("document_id")
                else "transcript_revision_id"
            )
        ] = ref["revision_id"]
        key = question_key(body.front)
        if db.scalar(
            select(Card.id).where(Card.deck_id == did, Card.question_key == key)
        ):
            raise HTTPException(409, "That question already exists in this deck.")
        card = Card(
            deck_id=did,
            uid=uuid4().hex,
            question_key=key,
            front=body.front,
            back=body.back,
            details=dict(
                tags=body.tags,
                explanation=body.explanation,
                sources=[ref],
                modified=touch(None),
            ),
        )
        db.add(card)
        db.flush()
        return {"id": card.id}


def owned(db, did, cid):
    c = require(db, Card, cid)
    if c.deck_id != did:
        raise HTTPException(404, "Card unavailable.")
    return c


@router.patch("/{did}/cards/{cid}")
def edit(did: int, cid: int, body: CardInput, request: Request):
    with Session(request.app.state.engine) as db, db.begin():
        db.execute(text("BEGIN IMMEDIATE"))
        c = owned(db, did, cid)
        key = question_key(body.front)
        if db.scalar(
            select(Card.id).where(
                Card.deck_id == did, Card.question_key == key, Card.id != cid
            )
        ):
            raise HTTPException(409, "That question already exists in this deck.")
        c.front = body.front
        c.back = body.back
        c.question_key = key
        c.details = dict(
            c.details or {},
            tags=body.tags,
            explanation=body.explanation,
            modified=touch(c.details),
        )
        return {"id": cid}


@router.delete("/{did}/cards/{cid}", status_code=204)
def remove(did: int, cid: int, request: Request):
    with Session(request.app.state.engine) as db, db.begin():
        db.delete(owned(db, did, cid))


@router.post("/{did}/cards/{cid}/reviews")
def review(did: int, cid: int, body: Review, request: Request):
    with Session(request.app.state.engine) as db, db.begin():
        db.execute(text("BEGIN IMMEDIATE"))
        c = owned(db, did, cid)
        history = list(
            db.scalars(
                select(CardReview)
                .where(CardReview.card_id == cid)
                .order_by(CardReview.id.desc())
            )
        )
        if len(history) != body.previous_reviews:
            raise HTTPException(409, "This card has a newer review. Reload the deck.")
        streak = 0
        for h in history:
            if h.outcome != "known":
                break
            streak += 1
        delay = (
            timedelta(days=min(30, 2 ** min(streak, 5)))
            if body.outcome == "known"
            else timedelta(minutes=10)
        )
        c.due = datetime.utcnow() + delay
        db.add(CardReview(card_id=cid, outcome=body.outcome, due=c.due))
        return {"due": c.due}


@router.get("/{did}/export/{fmt}")
def export(did: int, fmt: Literal["apkg", "csv", "tsv"], request: Request):
    with Session(request.app.state.engine) as db:
        d = require(db, Deck, did)
        cards = list(
            db.scalars(select(Card).where(Card.deck_id == did).order_by(Card.id))
        )
        if not cards:
            raise HTTPException(409, "Add cards before exporting.")
        return deck_export(d, cards, fmt)
