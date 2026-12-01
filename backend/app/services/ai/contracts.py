from collections.abc import AsyncIterator, Sequence
from contextlib import AbstractAsyncContextManager
from pathlib import Path
from typing import Protocol


class BatchTranscription(Protocol):
    def transcribe(self, media: Path) -> str: ...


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
