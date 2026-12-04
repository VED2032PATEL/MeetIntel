import hashlib
import json
import re
from datetime import date, datetime, time, timedelta, timezone
from typing import Literal
from uuid import uuid4
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError
from fastapi import APIRouter, HTTPException, Request
from pydantic import Field, field_validator
from sqlalchemy import select, text
from sqlalchemy.orm import Session
from app.api.decks import Input, references
from app.services.integrations.sources import display_reference
from app.api.documents import require
from app.api.intelligence import outdated
from app.models import Artifact, Capture, Task, SuggestionReceipt
from app.services.retrieval.index import corpus
from app.models import Segment, Element
from app.services.exports.productivity import (
    calendar_file,
    delimited,
    attachment,
    source_label,
    instant,
)

router = APIRouter(prefix="/api/tasks")
DATE = re.compile(
    r"\b(?:\d{4}-\d{2}-\d{2}|\d{1,2}[/-]\d{1,2}(?:[/-]\d{2,4})?|today|tomorrow|(?:next |this )?(?:monday|tuesday|wednesday|thursday|friday|saturday|sunday)|(?:jan(?:uary)?|feb(?:ruary)?|march|april|may|june|july|august|sept?(?:ember)?|oct(?:ober)?|nov(?:ember)?|dec(?:ember)?)\s+\d{1,2}(?:,? \d{4})?)\b|कल|आज",
    re.I,
)
DEADLINE = re.compile(
    r"\b(?:assignment|homework|project|exam(?:ination)?|quiz|submission|submit|deadline|deliverable)\b|परीक्षा|असाइनमेंट|जमा",
    re.I,
)
COMMIT = re.compile(
    r"\b(?:due|deadline|submit|scheduled|held|deliver by)\b|\b(?:exam(?:ination)?|quiz)\s+(?:is\s+)?on\b|तक|जमा|होगी",
    re.I,
)
CLOCK = re.compile(
    r"(?<![\d:])(?:([01]?\d|2[0-3]):([0-5]\d)\s*(am|pm)?\b|(1[0-2]|0?[1-9])\s*(am|pm)\b)",
    re.I,
)


def proposed_clock(evidence):
    matches = list(CLOCK.finditer(evidence))
    if len(matches) != 1:
        return None
    m = matches[0]
    hour = int(m[1] or m[4])
    marker = (m[3] or m[5] or "").lower()
    if marker:
        if not 1 <= hour <= 12:
            return None
        hour = hour % 12 + 12 * (marker == "pm")
    return f"{hour:02d}:{int(m[2] or 0):02d}"


TENTATIVE = re.compile(
    r"\b(?:might|perhaps|cancelled|canceled|maybe|tentative|could|if|not)\b|शायद|नहीं",
    re.I,
)


def zone(value):
    try:
        return ZoneInfo(value)
    except (ValueError, ZoneInfoNotFoundError):
        raise HTTPException(422, "Choose a valid IANA timezone.") from None


class Fields(Input):
    title: str = Field(min_length=1, max_length=500)
    description: str = Field("", max_length=6000)
    owner: str = Field("", max_length=200)
    original_date: str = Field("", max_length=240)
    due_day: date | None = None
    clock: time | None = None
    timezone: str = Field(max_length=100)
    date_confirmed: bool = False
    priority: Literal["", "low", "normal", "high"] = ""

    @field_validator("clock")
    @classmethod
    def clock_minutes(cls, v):
        if v and (v.second or v.microsecond or v.tzinfo):
            raise ValueError("Use a local hour and minute.")
        return v


def assign(t, b):
    zone(b.timezone)
    if b.clock and not b.due_day:
        raise HTTPException(422, "Choose a date for the time.")
    if b.date_confirmed and not b.due_day:
        raise HTTPException(422, "Choose a date to confirm.")
    clock = b.clock.strftime("%H:%M") if b.clock else None
    day = b.due_day.isoformat() if b.due_day else None
    if clock:
        instant(day, clock, b.timezone)
    old = t.details or {}
    t.title = b.title
    t.due_day = day
    t.details = {
        **old,
        **b.model_dump(exclude={"title", "due_day", "clock", "original_date"}),
        "clock": clock,
        "original_date": (
            old.get("original_date", b.original_date)
            if old.get("sources")
            else b.original_date
        ),
    }


def timing(t, default_zone):
    d = t.details or {}
    z = zone(d.get("timezone", default_zone))
    if (
        t.status != "accepted"
        or t.completed
        or not t.due_day
        or not d.get("date_confirmed")
    ):
        return ""
    now = datetime.now(timezone.utc)
    late = (
        instant(t.due_day, d["clock"], z.key) < now
        if d.get("clock")
        else t.due_day < now.astimezone(z).date().isoformat()
    )
    return "overdue" if late else "upcoming"


def view(t, default_zone):
    return {
        "description": "",
        "owner": "",
        "original_date": "",
        "date_confirmed": False,
        "clock": None,
        "priority": "",
        "timezone": default_zone,
        "sources": [],
        **(t.details or {}),
        "id": t.id,
        "title": t.title,
        "status": t.status,
        "completed": t.completed,
        "due_day": t.due_day,
        "timing": timing(t, default_zone),
    }


def resolve(expression, anchor):
    try:
        return date.fromisoformat(expression).isoformat()
    except ValueError:
        pass
    if anchor and expression.lower() in {"today", "tomorrow", "आज", "कल"}:
        return (
            anchor + timedelta(days=int(expression.lower() in {"tomorrow", "कल"}))
        ).isoformat()
    for fmt in ("%B %d, %Y", "%b %d, %Y", "%B %d %Y", "%b %d %Y"):
        try:
            return datetime.strptime(expression, fmt).date().isoformat()
        except ValueError:
            pass
    return None


@router.post("/suggestions")
def suggestions(request: Request):
    state = request.app.state
    tz = state.settings.app_timezone
    with Session(state.engine) as db, db.begin():
        db.execute(text("BEGIN IMMEDIATE"))
        anchors = {
            s.recording_id: s.created_at.replace(tzinfo=timezone.utc)
            .astimezone(zone(tz))
            .date()
            for s in db.scalars(
                select(Capture).where(Capture.recording_id.is_not(None))
            )
        }
        added = 0

        def save(title, evidence, owner, expression, refs):
            nonlocal added
            # Same statement on one source revision is imported once, even after rejection or deletion.
            identity = [
                sorted(
                    (
                        r.get("recording_id") or 0,
                        r.get("document_id") or 0,
                        r.get("segment_id") or 0,
                        r.get("element_id") or 0,
                        r.get("transcript_revision_id") or 0,
                        r.get("document_revision_id") or 0,
                    )
                    for r in refs
                ),
                " ".join(evidence.casefold().split()),
            ]
            key = hashlib.sha256(json.dumps(identity).encode()).hexdigest()
            if db.get(SuggestionReceipt, key):
                return
            anchor = (
                anchors.get(refs[0].get("recording_id"))
                if len(refs) == 1 and not refs[0].get("document_id")
                else None
            )
            db.add(SuggestionReceipt(key=key))
            dates = list(DATE.finditer(expression))
            proposed = resolve(dates[0].group(), anchor) if len(dates) == 1 else None
            clock = proposed_clock(evidence) if proposed else None
            task_zone = "UTC" if re.search(r"\b(?:UTC|GMT)\b", evidence) else tz
            db.add(
                Task(
                    uid=uuid4().hex,
                    title=title[:500],
                    status="suggested",
                    due_day=proposed,
                    details=dict(
                        description=evidence,
                        evidence=evidence,
                        owner=owner,
                        original_date=expression,
                        timezone=task_zone,
                        clock=clock,
                        date_confirmed=False,
                        priority="",
                        sources=refs,
                    ),
                )
            )
            db.flush()
            added += 1

        for a in db.scalars(
            select(Artifact).where(
                Artifact.kind.in_(["meeting", "lecture"]),
                Artifact.cache_key.is_not(None),
            )
        ):
            if outdated(db, a):
                continue
            items = [
                i
                for i in json.loads(a.content)
                if i["kind"] in {"action", "deadline", "follow_up"}
                and i.get("evidence")
            ]
            if not items:
                continue

            def verified_citation(key, evidence):
                link = a.details.get("links", {}).get(key, {})
                if link.get("segment_id"):
                    segment = db.get(Segment, link["segment_id"])
                    return bool(
                        segment
                        and segment.revision_id == link.get("transcript_revision_id")
                        and segment.recording_id == link.get("recording_id")
                        and evidence in segment.text
                    )
                if link.get("element_id"):
                    from app.models import Page

                    value = db.scalar(
                        select(Element.text)
                        .join(Page)
                        .where(
                            Element.id == link["element_id"],
                            Page.document_id == link.get("document_id"),
                            Page.revision_id == link.get("document_revision_id"),
                            Page.number == link.get("page_number"),
                        )
                    )
                    return bool(value and evidence in value)
                return False

            for item in items:
                evidence = item["evidence"]
                cites = [c for c in item["cites"] if verified_citation(c, evidence)]
                if not cites or TENTATIVE.search(evidence):
                    continue
                if item["kind"] == "follow_up" and not re.search(
                    r"\b(agreed|will|assigned|shall|committed)\b", evidence, re.I
                ):
                    continue
                owner = item.get("owner", "")
                deadline = item.get("deadline_text", "")
                if owner not in evidence or deadline not in evidence:
                    continue
                save(
                    item["text"],
                    evidence,
                    owner,
                    deadline,
                    references(db, a, dict(cites=cites)),
                )
        for key, kind, title, content, loc in corpus(db):
            if kind not in {"document", "transcript"}:
                continue
            for sentence in re.split(r"(?<=[.!?।])\s+|[\r\n]+", content):
                if (
                    not DEADLINE.search(sentence)
                    or not COMMIT.search(sentence)
                    or TENTATIVE.search(sentence)
                    or sentence.rstrip().endswith("?")
                ):
                    continue
                match = DATE.search(sentence)
                if not match:
                    continue
                ref = dict(loc, title=title)
                ref[
                    (
                        "document_revision_id"
                        if kind == "document"
                        else "transcript_revision_id"
                    )
                ] = loc["revision_id"]
                dates = list(DATE.finditer(sentence))
                original = sentence[dates[0].start() : dates[-1].end()]
                save(sentence, sentence, "", original, [ref])
        return {"added": added}


@router.get("")
def listing(request: Request):
    with Session(request.app.state.engine) as db:
        rows = [
            view(t, request.app.state.settings.app_timezone)
            for t in db.scalars(select(Task).order_by(Task.id.desc()))
        ]
        for row in rows:
            row["sources"] = [display_reference(db, r) for r in row["sources"]]
        return rows


@router.post("", status_code=201)
def create(body: Fields, request: Request):
    with Session(request.app.state.engine) as db, db.begin():
        t = Task(uid=uuid4().hex, status="accepted")
        assign(t, body)
        db.add(t)
        db.flush()
        return view(t, body.timezone)


@router.patch("/{tid}")
def edit(tid: int, body: Fields, request: Request):
    with Session(request.app.state.engine) as db, db.begin():
        t = require(db, Task, tid)
        assign(t, body)
        return view(t, body.timezone)


@router.post("/{tid}/state/{action}")
def transition(
    tid: int,
    action: Literal["accept", "reject", "complete", "reopen"],
    request: Request,
):
    with Session(request.app.state.engine) as db, db.begin():
        db.execute(text("BEGIN IMMEDIATE"))
        t = require(db, Task, tid)
        if action in {"accept", "reject"}:
            t.status = "accepted" if action == "accept" else "rejected"
            if t.status == "rejected":
                t.completed = False
        elif t.status != "accepted":
            raise HTTPException(409, "Accept this suggestion first.")
        else:
            t.completed = action == "complete"
        return view(t, request.app.state.settings.app_timezone)


@router.delete("/{tid}", status_code=204)
def remove(tid: int, request: Request):
    with Session(request.app.state.engine) as db, db.begin():
        db.delete(require(db, Task, tid))


class Export(Input):
    ids: list[int] = Field(default_factory=list, max_length=10000)
    upcoming: bool = False
    include_source: bool = False
    duration: int | None = Field(None, ge=1, le=1440)


@router.post("/export/{fmt}")
def export(fmt: Literal["csv", "json", "ics"], body: Export, request: Request):
    with Session(request.app.state.engine) as db:
        if body.upcoming and body.ids:
            raise HTTPException(422, "Choose selected tasks or upcoming tasks.")
        tz = request.app.state.settings.app_timezone
        if body.upcoming:
            tasks = [
                t
                for t in db.scalars(
                    select(Task).where(
                        Task.status == "accepted", Task.completed == False
                    )
                )
                if timing(t, tz) == "upcoming"
            ]
        else:
            tasks = [require(db, Task, i) for i in dict.fromkeys(body.ids)]
        if not tasks or any(t.status != "accepted" for t in tasks):
            raise HTTPException(409, "Select reviewed and accepted tasks.")
        if fmt == "ics":
            return calendar_file(tasks, body.include_source, body.duration)
        rows = [view(t, tz) for t in tasks]
        for row in rows:
            if not body.include_source:
                row.pop("sources")
                row.pop("evidence", None)
        if fmt == "json":
            return attachment(
                json.dumps(rows, ensure_ascii=False, indent=2).encode(),
                "meetintel-tasks.json",
                "application/json",
            )
        keys = [
            "id",
            "title",
            "description",
            "owner",
            "original_date",
            "due_day",
            "clock",
            "timezone",
            "date_confirmed",
            "priority",
            "status",
            "completed",
        ]
        if body.include_source:
            keys.append("sources")
            for row in rows:
                row["sources"] = " | ".join(map(source_label, row["sources"]))
        return attachment(
            delimited([keys, *([r.get(k) for k in keys] for r in rows)]),
            "meetintel-tasks.csv",
            "text/csv",
        )
