"""Decode a single local media file to a sample-aligned PCM playback timeline."""

import re
import hashlib
import shutil
import wave
from pathlib import Path

import av
from sqlalchemy import select
from sqlalchemy.orm import Session
from app.models import Recording

RATE = 16000
FORMATS = {
    "mp3": "mp3",
    "wav": "wav",
    "flac": "flac",
    "ogg": "ogg",
    "webm": "matroska",
    "mkv": "matroska",
    "m4a": "mov",
    "mp4": "mov",
    "mov": "mov",
}


class InvalidMedia(ValueError):
    pass


def rename_managed(source, destination):
    """Briefly retry Windows sharing violations from scanners and sync clients."""
    from time import sleep

    for attempt in range(5):
        try:
            source.rename(destination)
            return
        except PermissionError as exc:
            if getattr(exc, "winerror", None) not in (5, 32) or destination.exists() or attempt == 4:
                raise
            sleep(0.05 * (2**attempt))


def owner_marker(engine):
    return hashlib.sha256(str(engine.url.database).encode()).hexdigest()


def recover_files(engine, root):
    """Reconcile only directories marked for this database, while holding the worker owner lock."""
    base = (root / "recordings").resolve()
    if not base.is_dir():
        return
    fingerprint = owner_marker(engine)
    with Session(engine) as db:
        owned = set(db.scalars(select(Recording.media_path)))
    for folder in base.iterdir():
        marker = folder / ".meetintel-owner"
        if (
            folder.resolve().parent != base
            or not marker.is_file()
            or marker.read_text() != fingerprint
        ):
            continue
        key = folder.name.removeprefix(".delete-")
        if re.fullmatch("[0-9a-f]{32}", key):
            if key not in owned:
                shutil.rmtree(folder)
            elif folder.name != key and not (base / key).exists():
                folder.rename(base / key)
        elif folder.name.startswith(".upload-"):
            shutil.rmtree(folder)


def storage_directory(root: Path, key: str) -> Path:
    if not re.fullmatch("[0-9a-f]{32}", key or ""):
        raise InvalidMedia("No managed media is available for this recording.")
    base = (root / "recordings").resolve()
    path = (base / key).resolve()
    if path.parent != base:
        raise InvalidMedia("Invalid recording storage location.")
    return path


def normalize(source: Path, playback: Path, extension: str, max_seconds: int):
    if extension not in FORMATS:
        raise InvalidMedia("Unsupported file format.")
    try:
        return _decode(source, playback, extension, max_seconds)
    except (av.FFmpegError, EOFError, ValueError, OverflowError) as exc:
        if isinstance(exc, InvalidMedia):
            raise
        raise InvalidMedia("The media could not be decoded completely.") from None


def _decode(source, playback, extension, max_seconds):
    if extension == "wav":
        with source.open("rb") as file:
            header = file.read(12)
        declared = int.from_bytes(header[4:8], "little")
        if (
            header[:4] == b"RIFF"
            and declared != 0xFFFFFFFF
            and declared + 8 > source.stat().st_size
        ):
            raise InvalidMedia("WAV data ended before its declared size.")
    # Restrict the demuxers and protocols before FFmpeg probes untrusted content.
    with av.open(
        str(source),
        options={
            "format_whitelist": "mp3,wav,flac,ogg,matroska,webm,mov,m4a,mp4,3gp,3g2,mj2",
            "protocol_whitelist": "file",
            "enable_drefs": "0",
            "err_detect": "explode",
        },
    ) as container:
        if (
            FORMATS[extension] not in container.format.name.split(",")
            or not container.streams.audio
        ):
            raise InvalidMedia(
                "The content must match the file format and contain an audio track."
            )
        stream = container.streams.audio[0]
        converter = av.AudioResampler(format="s16", layout="mono", rate=RATE)
        written = 0
        decoded = 0
        origin = (container.start_time or 0) / av.time_base
        silence = bytes(RATE * 2)
        with wave.open(str(playback), "wb") as out:
            out.setparams((1, 2, RATE, 0, "NONE", ""))

            def write(frame):
                nonlocal written, decoded
                target = (
                    written
                    if frame.pts is None
                    else max(
                        0, round((float(frame.pts * frame.time_base) - origin) * RATE)
                    )
                )
                if max(target, written) + frame.samples > max_seconds * RATE:
                    raise InvalidMedia(
                        "Decoded audio exceeds the configured duration limit."
                    )
                gap = target - written
                # Codec time bases can round PTS by a fraction of a millisecond.
                if abs(gap) <= 16:
                    gap = 0
                while gap > 0:
                    count = min(gap, RATE)
                    out.writeframesraw(silence[: count * 2])
                    written += count
                    gap -= count
                trim = min(max(-gap, 0), frame.samples)
                data = memoryview(frame.planes[0])[trim * 2 : frame.samples * 2]
                out.writeframesraw(data)
                written += frame.samples - trim
                decoded += frame.samples

            for packet in container.demux(stream, *container.streams.video):
                if packet.is_corrupt:
                    raise InvalidMedia("A corrupt media packet was found.")
                for frame in packet.decode():
                    if frame.is_corrupt:
                        raise InvalidMedia("A corrupt media frame was found.")
                    if packet.stream.type != "audio":
                        continue
                    for output in converter.resample(frame):
                        write(output)
            for output in converter.resample(None):
                write(output)
        if not decoded:
            raise InvalidMedia("The file contains no decodable audio.")
        duration_ms = round(written * 1000 / RATE)
        if stream.duration is not None:
            expected = (
                float((stream.duration + (stream.start_time or 0)) * stream.time_base)
                - origin
            )
            if expected - written / RATE > 0.5:
                raise InvalidMedia("Audio ended before its declared duration.")
        return duration_ms, {
            "container": container.format.name,
            "audio_codec": stream.codec_context.name,
            "source_sample_rate": stream.codec_context.sample_rate,
            "channels": stream.codec_context.channels,
            "video_streams": len(container.streams.video),
            "playback_sample_rate": RATE,
        }
