from fastapi import HTTPException

from app.models import Segment, Speaker, TranscriptRevision, Word
from .jobs import read_transcript


def revise(db, rid, number, edits, note, extra=None):
    """Caller owns a write transaction. Never change a cited source segment."""
    source = read_transcript(db, rid)
    if not source or source["revision"] != number:
        raise HTTPException(
            409, "A newer transcript is available. Reload before saving."
        )
    segments = source.pop("segments")
    source.pop("revision")
    if edits.keys() - {s["id"] for s in segments}:
        raise HTTPException(422, "Unknown segment in this revision.")
    for s in segments:
        patch = edits.get(s["id"], {})
        if patch.get("text", s["text"]) != s["text"]:
            s["words"] = []
        s.update(patch)
    source.update(extra or {})
    source["text"] = " ".join(s["text"].strip() for s in segments).strip()
    rev = TranscriptRevision(
        recording_id=rid, number=number + 1, result_info=source, note=note
    )
    db.add(rev)
    db.flush()
    speakers = {}
    for s in segments:
        name = s["speaker"]
        if name and name not in speakers:
            speaker = Speaker(recording_id=rid, name=name)
            db.add(speaker)
            db.flush()
            speakers[name] = speaker.id
        segment = Segment(
            recording_id=rid,
            revision_id=rev.id,
            text=s["text"],
            start_ms=s["start_ms"],
            end_ms=s["end_ms"],
            speaker_id=speakers.get(name),
        )
        db.add(segment)
        db.flush()
        db.add_all(
            Word(
                segment_id=segment.id,
                text=w["text"],
                start_ms=w["start_ms"],
                end_ms=w["end_ms"],
            )
            for w in s["words"]
        )
    return rev.number
