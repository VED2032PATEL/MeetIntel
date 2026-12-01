from collections.abc import AsyncIterator, Sequence
from contextlib import AbstractAsyncContextManager
from pathlib import Path
from typing import Protocol
from collections.abc import Callable
from app.schemas.transcription import TranscriptResult, TranscriptionOptions


class BatchTranscription(Protocol):
    def recognize(self, media: Path, recording_id: int, duration_ms: int,
                  options: TranscriptionOptions, progress: Callable[[int], None]) -> TranscriptResult: ...


class LiveStream(Protocol):
    async def send(self, pcm16: bytes) -> None: ...
    async def end_input(self) -> None: ...
    def results(self) -> AsyncIterator[str]: ...


class LiveTranscription(Protocol):
    def open(self) -> AbstractAsyncContextManager[LiveStream]: ...


class TextGeneration(Protocol):
    def generate(self, prompt: str, scopes: frozenset[str]) -> str: ...


class DocumentExtraction(Protocol):
    def extract(self, document: Path) -> Sequence[tuple[int, str]]: ...


class EmbeddingGeneration(Protocol):
    def embed(self, texts: Sequence[str]) -> Sequence[Sequence[float]]: ...
