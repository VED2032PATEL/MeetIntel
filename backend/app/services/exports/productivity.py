"""Local file formats for reviewed study and productivity data."""

import csv
import hashlib
import html
import io
import itertools
import json
import re
import sqlite3
import time
import zipfile
from datetime import date, datetime, timedelta, timezone
from zoneinfo import ZoneInfo
import genanki
from icalendar import Calendar, Event
from fastapi import HTTPException, Response


def attachment(content, filename, mime):
    return Response(
        content,
        media_type=mime,
        headers={
            "Content-Disposition": f'attachment; filename="{filename}"',
            "Cache-Control": "no-store",
            "X-Content-Type-Options": "nosniff",
        },
    )


def delimited(rows, delimiter=","):
    buf = io.StringIO(newline="")
    writer = csv.writer(buf, delimiter=delimiter)
    for row in rows:
        fields = []
        for value in row:
            cell = "" if value is None else str(value)
            if cell.lstrip().lstrip("\ufeff").lstrip().startswith(
                ("=", "+", "-", "@", "＝", "＋", "－", "＠")
            ) or cell.startswith(("\t", "\r", "\n")):
                cell = "'" + cell
            fields.append(cell)
        writer.writerow(fields)
    return buf.getvalue().encode("utf-8")


def source_label(ref):
    if ref.get("document_id"):
        return f'{ref["title"]} · {ref.get("page_kind","page")} {ref["page_number"]}'
    return f'{ref["title"]} · {ref["start_ms"]/1000:.3f} s'


def escape_field(value):
    plain = re.sub(r"[\x00-\x08\x0b-\x1f\x7f]", "", value)
    return (
        html.escape(plain)
        .replace("[", "&#91;")
        .replace("]", "&#93;")
        .replace("\n", "<br>")
    )


def deck_export(deck, cards, fmt):
    fields = ["Question", "Answer", "Explanation", "Sources", "Tags"]
    if fmt == "apkg":
        model = genanki.Model(
            1865914053,
            "MeetIntel sourced card",
            fields=[{"name": s} for s in [*fields[:-1], "Topics"]],
            templates=[
                {
                    "name": "Recall",
                    "qfmt": "{{Question}}",
                    "afmt": "{{FrontSide}}<hr id=answer>{{Answer}}<p>{{Explanation}}</p><small>{{Sources}}</small>",
                }
            ],
        )
        deck_id = (
            int.from_bytes(hashlib.sha256(deck.uid.encode()).digest()[:6], "big") or 1
        )
        target = genanki.Deck(deck_id, html.escape(deck.name))
    rows = [fields]
    for c in cards:
        details = c.details or {}
        tags = list(dict.fromkeys([*(deck.tags or []), *details.get("tags", [])]))
        values = [
            c.front,
            c.back,
            details.get("explanation", ""),
            " | ".join(map(source_label, details.get("sources", []))),
            " ".join(tags),
        ]
        if fmt == "apkg":
            target.add_note(
                genanki.Note(
                    model=model,
                    fields=list(map(escape_field, values)),
                    guid=genanki.guid_for(c.uid),
                    tags=tags,
                )
            )
        else:
            rows.append(values)
    if fmt == "apkg":
        # The library's convenience file writer leaves a temporary database behind.
        # Keep notes in memory while building its standard collection.
        buf = io.BytesIO()
        db = sqlite3.connect(":memory:")
        try:
            stamp = time.time()
            genanki.Package(target).write_to_db(
                db.cursor(), stamp, itertools.count(int(stamp * 1000))
            )
            db.executemany(
                "UPDATE notes SET mod=? WHERE guid=?",
                [
                    (
                        (c.details or {}).get("modified", int(stamp)),
                        genanki.guid_for(c.uid),
                    )
                    for c in cards
                ],
            )
            db.commit()
            with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as package:
                package.writestr("collection.anki2", db.serialize())
                package.writestr("media", "{}")
        finally:
            db.close()
        return attachment(
            buf.getvalue(), f"deck-{deck.id}.apkg", "application/octet-stream"
        )
    return attachment(
        delimited(rows, "\t" if fmt == "tsv" else ","),
        f"deck-{deck.id}.{fmt}",
        "text/tab-separated-values" if fmt == "tsv" else "text/csv",
    )


def instant(day, clock, zone):
    naive = datetime.fromisoformat(day + "T" + clock)
    local = ZoneInfo(zone)
    candidates = set()
    for fold in (0, 1):
        utc = naive.replace(tzinfo=local, fold=fold).astimezone(timezone.utc)
        if utc.astimezone(local).replace(tzinfo=None) == naive:
            candidates.add(utc)
    if len(candidates) != 1:
        raise HTTPException(
            422,
            "This local time is ambiguous or skipped by daylight saving. Choose another time or specify UTC.",
        )
    return candidates.pop()


def calendar_file(tasks, include_source, duration):
    cal = Calendar()
    cal.add("prodid", "-//MeetIntel//Local Tasks//EN")
    cal.add("version", "2.0")
    for t in tasks:
        d = t.details or {}
        if t.status != "accepted" or not t.due_day or not d.get("date_confirmed"):
            raise HTTPException(
                409, "Confirm every selected deadline before calendar export."
            )
        e = Event()
        e.add("uid", t.uid + "@meetintel.local")
        e.add("dtstamp", datetime.now(timezone.utc))
        e.add("summary", t.title)
        desc = d.get("description", "")
        if include_source:
            desc += "\n" + "\n".join(map(source_label, d.get("sources", [])))
        e.add("description", desc.strip())
        if d.get("clock"):
            start = instant(t.due_day, d["clock"], d["timezone"])
            e.add("dtstart", start)
            if duration:
                e.add("dtend", start + timedelta(minutes=duration))
        else:
            day = date.fromisoformat(t.due_day)
            e.add("dtstart", day)
            e.add("dtend", day + timedelta(days=1))
        cal.add_component(e)
    return attachment(cal.to_ical(), "meetintel-calendar.ics", "text/calendar")
