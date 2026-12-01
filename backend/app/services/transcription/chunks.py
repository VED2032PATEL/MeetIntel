from array import array
from contextlib import contextmanager
from dataclasses import dataclass
from decimal import Decimal
from pathlib import Path
import re
import tempfile
import unicodedata
import wave

from app.schemas.transcription import Interval, TranscriptSegment
from .errors import IncompleteTranscript
from .media import RATE


@dataclass
class Chunk:
    path: Path
    start_ms: int
    duration_ms: int
    number: int


@contextmanager
def audio_chunks(path, directory, seconds, overlap):
    with (
        tempfile.TemporaryDirectory(dir=directory) as tmp,
        wave.open(str(path), "rb") as audio,
    ):

        def iterate():
            start = 0
            number = 0
            total = audio.getnframes()
            while start < total:
                number += 1
                audio.setpos(start)
                frames = min(total - start, seconds * RATE)
                target = Path(tmp) / "chunk.wav"
                with wave.open(str(target), "wb") as out:
                    out.setparams((1, 2, RATE, 0, "NONE", ""))
                    remaining = frames
                    while remaining:
                        data = audio.readframes(min(remaining, RATE))
                        if not data:
                            raise IncompleteTranscript(
                                "Local audio ended during chunking."
                            )
                        out.writeframesraw(data)
                        remaining -= len(data) // 2
                yield Chunk(
                    target,
                    round(start * 1000 / RATE),
                    round(frames * 1000 / RATE),
                    number,
                )
                if start + frames == total:
                    break
                start += frames - overlap * RATE

        yield iterate()


def offset_ms(value):
    if not isinstance(value, str) or not re.fullmatch(r"\d+(?:\.\d+)?s", value):
        raise IncompleteTranscript(
            "Gemini returned a missing or invalid word timestamp."
        )
    return round(Decimal(value[:-1]) * 1000)


def letters(value):
    return "".join(
        c
        for c in unicodedata.normalize("NFC", value).casefold()
        if unicodedata.category(c)[0] in "LMN"
    )


def has_audio_after(path, ms):
    # Substantial unannotated signal needs review; digital silence is safe to accept.
    with wave.open(str(path), "rb") as audio:
        audio.setpos(min(audio.getnframes(), ms * RATE // 1000))
        while data := audio.readframes(RATE // 4):
            samples = array("h", data)
            if sum(s * s for s in samples) > len(samples) * 100 * 100:
                return True
    return False


def parse_response(result, chunk):
    if getattr(result, "status", None) != "completed":
        raise IncompleteTranscript("Gemini did not complete the transcription.")
    words = []
    language = None
    saw_content = False
    for step in getattr(result, "steps", []) or []:
        if getattr(step, "type", None) != "model_output":
            continue
        for content in getattr(step, "content", []) or []:
            saw_content = True
            language = getattr(content, "language_code", None) or language
            for annotation in getattr(content, "annotations", []) or []:
                if getattr(annotation, "type", None) != "word_info":
                    continue
                start, end = (
                    offset_ms(annotation.start_offset),
                    offset_ms(annotation.end_offset),
                )
                if (
                    end < start
                    or end > chunk.duration_ms
                    or (words and start + chunk.start_ms < words[-1].start_ms)
                ):
                    raise IncompleteTranscript(
                        "Gemini returned inconsistent word timestamps."
                    )
                speaker = getattr(annotation, "speaker", None)
                words.append(
                    Interval(
                        text=annotation.text,
                        start_ms=start + chunk.start_ms,
                        end_ms=end + chunk.start_ms,
                        speaker=f"Chunk {chunk.number} · {speaker}"
                        if speaker
                        else None,
                    )
                )
    if not saw_content:
        raise IncompleteTranscript("Gemini returned no model output.")
    text = getattr(result, "output_text", None) or ""
    if letters(text) != letters("".join(w.text for w in words)):
        raise IncompleteTranscript(
            "Gemini text and word annotations disagree. Retry or review the audio."
        )
    covered = words[-1].end_ms - chunk.start_ms if words else 0
    if (not words or chunk.duration_ms - covered > 2500) and has_audio_after(
        chunk.path, covered + 100 if words else 0
    ):
        raise IncompleteTranscript(
            "Audio continues beyond Gemini's transcript. Retry with smaller chunks."
        )
    return words, language, text


def merge_words(existing, incoming, start_ms, overlap_ms):
    if not existing or not incoming:
        return existing + incoming, False
    # Align a repeated suffix/prefix using both lexical identity and absolute time.
    tail = [w for w in existing if w.end_ms >= start_ms - 300]
    head = [w for w in incoming if w.start_ms <= start_ms + overlap_ms + 300]
    for n in range(min(len(tail), len(head)), 0, -1):
        if all(
            letters(a.text) == letters(b.text) and abs(a.start_ms - b.start_ms) < 500
            for a, b in zip(tail[-n:], head[:n])
        ):
            return existing + incoming[n:], False
    if not tail or not head or incoming[0].start_ms >= existing[-1].end_ms:
        return existing + incoming, False
    boundary = start_ms + overlap_ms // 2
    left = [w for w in existing if (w.start_ms + w.end_ms) // 2 < boundary]
    right = [w for w in incoming if (w.start_ms + w.end_ms) // 2 >= boundary]
    return sorted(left + right, key=lambda w: w.start_ms), True


def segments_from_words(words):
    groups = []
    for word in words:
        if (
            not groups
            or groups[-1][-1].speaker != word.speaker
            or word.start_ms - groups[-1][-1].end_ms > 800
            or len(groups[-1]) >= 22
        ):
            groups.append([])
        groups[-1].append(word)
    return [
        TranscriptSegment(
            start_ms=g[0].start_ms,
            end_ms=max(w.end_ms for w in g),
            text=" ".join(w.text.strip() for w in g),
            speaker=g[0].speaker,
            words=g,
        )
        for g in groups
    ]
