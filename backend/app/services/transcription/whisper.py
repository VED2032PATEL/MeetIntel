import gc
import re
from contextlib import nullcontext
from pathlib import Path
from time import monotonic

from app.schemas.transcription import Interval, TranscriptResult, TranscriptSegment
from .chunks import Chunk, audio_chunks
from .errors import TranscriptionError

WINDOW_SECONDS = 600


def cuda_reason(exc):
    message = str(exc).lower()
    dll = re.search(r"(?:cublas|cudnn|cudart|nvrtc)[a-z0-9_]*\.dll", message)
    if dll:
        return f"CUDA could not load {dll.group()}."
    for phrase in (
        "out of memory",
        "driver version is insufficient",
        "no cuda-capable device",
        "no kernel image",
        "unsupported compute type",
        "invalid device ordinal",
    ):
        if phrase in message:
            return f"CUDA reported {phrase}."
    return f"CUDA initialization or inference failed ({type(exc).__name__})."


def decode_window(model, chunk, options, duration_ms, progress):
    language = options.language if options.language in ("en", "hi") else None
    stream, info = model.transcribe(
        str(chunk.path),
        language=language,
        beam_size=options.beam_size,
        vad_filter=options.vad,
        word_timestamps=True,
        task="transcribe",
    )
    segments = []
    try:
        for item in stream:
            start = round(item.start * 1000)
            end = round(item.end * 1000)
            if end > chunk.duration_ms + 100:
                raise TranscriptionError(
                    "Whisper returned timestamps outside the audio."
                )
            start = chunk.start_ms + min(start, chunk.duration_ms)
            end = chunk.start_ms + min(end, chunk.duration_ms)
            words = [
                Interval(
                    start_ms=max(start, chunk.start_ms + round(w.start * 1000)),
                    end_ms=min(end, chunk.start_ms + round(w.end * 1000)),
                    text=w.word,
                )
                for w in item.words or []
            ]
            segments.append(
                TranscriptSegment(
                    start_ms=start, end_ms=end, text=item.text, words=words
                )
            )
            progress(min(98, int(98 * end / duration_ms)))
    finally:
        if hasattr(stream, "close"):
            stream.close()
    return segments, info.language if language is None and segments else None


def recognize(adapter, media: Path, recording_id, duration_ms, options, progress):
    import ctranslate2
    from faster_whisper import WhisperModel

    started = monotonic()
    with adapter.resources.acquire():
        try:
            directory = adapter.model_directory(options.model)
        except (OSError, ValueError, RuntimeError):
            raise TranscriptionError(
                f"Install the {options.model} model with scripts/download_model.py."
            ) from None
        reason = None

        def decode(device, compute):
            model = WhisperModel(
                str(directory),
                device=device,
                compute_type=compute,
                local_files_only=True,
            )
            segments, languages = [], set()
            windows = (
                audio_chunks(media, adapter.settings.data_dir, WINDOW_SECONDS, 0)
                if duration_ms > WINDOW_SECONDS * 1000
                else nullcontext([Chunk(media, 0, duration_ms, 1)])
            )
            try:
                with windows as chunks:
                    for chunk in chunks:
                        progress(min(98, int(98 * chunk.start_ms / duration_ms)))
                        items, language = decode_window(
                            model, chunk, options, duration_ms, progress
                        )
                        segments.extend(items)
                        if language:
                            languages.add(language)
            finally:
                del model
            warnings = [] if segments else ["No speech was detected."]
            if len(languages) > 1:
                warnings.append(
                    "Languages detected across audio windows: "
                    + ", ".join(sorted(languages))
                )
            return TranscriptResult(
                recording_id=recording_id,
                provider="faster-whisper",
                model=options.model,
                language=next(iter(languages)) if len(languages) == 1 else None,
                duration_ms=duration_ms,
                text=" ".join(s.text.strip() for s in segments).strip(),
                segments=segments,
                device=device,
                compute_type=compute,
                processing_seconds=monotonic() - started,
                fallback_reason=reason,
                warnings=warnings,
            )

        progress(1)
        if options.device != "cpu":
            try:
                if not ctranslate2.get_cuda_device_count():
                    raise RuntimeError("No CUDA-capable device")
                supported = ctranslate2.get_supported_compute_types("cuda")
                compute = next(
                    (c for c in ("int8_float16", "int8") if c in supported), None
                )
                if not compute:
                    raise RuntimeError("Unsupported compute type")
                return decode("cuda", compute)
            except TranscriptionError:
                raise
            except (RuntimeError, OSError, ValueError) as exc:
                reason = cuda_reason(exc)
                if not adapter.settings.enable_cpu_fallback:
                    raise TranscriptionError(reason) from None
            gc.collect()
            progress(1)
        return decode("cpu", "int8")
