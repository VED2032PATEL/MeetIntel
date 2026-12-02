import json
import os
import subprocess
import tempfile
from collections import defaultdict
from bisect import bisect_right
from pathlib import Path
from sqlalchemy import update
from sqlalchemy.orm import Session
from app.core.config import ROOT
from app.models import Job, Recording
from app.services.transcription.errors import Cancelled, TranscriptionError
from app.services.transcription.jobs import read_transcript
from app.services.transcription.media import storage_directory
from app.services.transcription.revisions import revise
from app.workers.queue import now


def align(segments, intervals, duration):
    """Merge same-speaker tracks before measuring intersections; retain cross-talk."""
    groups = defaultdict(list)
    for start, end, speaker in sorted(intervals):
        start, end = max(start, 0), min(end, duration)
        if end <= start:
            continue
        spans = groups[speaker]
        if spans and start <= spans[-1][1]:
            spans[-1][1] = max(spans[-1][1], end)
        else:
            spans.append([start, end])
    edits = {}
    for s in segments:
        scores = []
        for speaker, spans in groups.items():
            first = bisect_right(spans, s["start_ms"], key=lambda span: span[1])
            covered = 0
            for i in range(first, len(spans)):
                start, end = spans[i]
                if start >= s["end_ms"]:
                    break
                covered += min(end, s["end_ms"]) - max(start, s["start_ms"])
            if covered:
                scores.append((covered, speaker))
        scores.sort(reverse=True)
        name = None
        if scores and scores[0][0] > 0:
            best, name = scores[0]
            if best < (s["end_ms"] - s["start_ms"]) / 2 or (
                len(scores) > 1 and scores[1][0] >= best * 0.8
            ):
                name = None
        edits[s["id"]] = {"speaker": name}
    return edits, {
        "intervals": groups,
        "speaking_ms": {s: sum(b - a for a, b in spans) for s, spans in groups.items()},
    }


def execute(worker, job, settings):
    rid, revision = job.recording_id, job.payload["revision"]
    with Session(worker.engine) as db:
        tr = read_transcript(db, rid, revision)
        recording = db.get(Recording, rid)
        audio = (
            storage_directory(settings.data_dir, recording.media_path) / "playback.wav"
        )
    model = settings.data_dir / "models" / "speaker-diarization-community-1"
    python = ROOT / ".venv-diarization" / "Scripts" / "python.exe"
    if (
        not settings.enable_diarization
        or not (model / "config.yaml").is_file()
        or not python.is_file()
    ):
        raise TranscriptionError(
            "Configure the isolated Pyannote environment and download Community-1 first."
        )
    with tempfile.TemporaryDirectory(dir=settings.data_dir) as temp:
        dest = Path(temp) / "turns.json"
        env = {
            k: v
            for k, v in os.environ.items()
            if k.upper() not in {"GEMINI_API_KEY", "HF_TOKEN", "GOOGLE_API_KEY"}
        }
        env.update(HF_HUB_OFFLINE="1", PYANNOTE_METRICS_ENABLED="0")
        args = [
            str(python),
            str(ROOT / "scripts/diarize_local.py"),
            str(model),
            str(audio),
            str(dest),
            str(job.payload.get("count") or ""),
        ]
        with subprocess.Popen(
            args, env=env, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL
        ) as proc:
            try:
                while proc.poll() is None:
                    if not worker.queue.progress(job, 10):
                        raise Cancelled("Diarization cancelled.")
                    try:
                        proc.wait(timeout=1)
                    except subprocess.TimeoutExpired:
                        continue
            finally:
                if proc.poll() is None:
                    proc.kill()
            if proc.returncode:
                raise TranscriptionError(
                    "Local Pyannote inference failed. Verify the isolated model installation."
                )
        edits, activity = align(
            tr["segments"], json.loads(dest.read_text()), tr["duration_ms"]
        )
    with Session(worker.engine) as db, db.begin():
        updated = db.execute(
            update(Job)
            .where(
                Job.id == job.id,
                Job.state == "processing",
                Job.attempts == job.attempts,
            )
            .values(state="completed", progress=100, finished_at=now())
        )
        if not updated.rowcount:
            raise Cancelled("Diarization cancelled.")
        if read_transcript(db, rid)["revision"] != revision:
            raise TranscriptionError(
                "Transcript changed. Run diarization on the current revision."
            )
        revise(
            db,
            rid,
            revision,
            edits,
            "Local speaker diarization",
            {"speaker_activity": activity},
        )
