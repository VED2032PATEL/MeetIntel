"""Configured provider entry points for backend jobs."""
from contextlib import AsyncExitStack, asynccontextmanager

from sqlalchemy.orm import Session

from .gemini import GeminiFlashLite, GeminiTranscribe, GeminiTranscribeLive
from .local import FasterWhisper, Ollama


class Providers:
    def __init__(self, policy, resources):
        self.policy = policy
        self.local_batch = FasterWhisper(policy.settings, resources)
        self.local_text = Ollama(policy.settings, resources)
        self.cloud_batch = GeminiTranscribe(policy)
        self.cloud_text = GeminiFlashLite(policy)
        self.cloud_live = GeminiTranscribeLive(policy)

    def transcribe(self, media):
        return self.policy.dispatch("batch", {"audio"}, lambda: self.local_batch.transcribe(media),
                                    lambda: self.cloud_batch.transcribe(media))

    def generate(self, prompt, scopes):
        return self.policy.dispatch("generation", scopes, lambda: self.local_text.generate(prompt, scopes),
                                    lambda: self.cloud_text.generate(prompt, scopes))

    @asynccontextmanager
    async def live(self, local_provider):
        """Fall back during session setup. Never replay an already-started microphone stream."""
        s = self.policy.settings
        async with AsyncExitStack() as stack:
            stream = None
            if s.ai_provider != "offline" and s.live_transcription_provider != "local":
                try:
                    with Session(self.policy.engine) as db:
                        self.policy.check(db, "live", {"live_audio"})
                    stream = await stack.enter_async_context(self.cloud_live.open())
                except Exception:
                    if s.ai_provider != "automatic":
                        raise
            if stream is None:
                stream = await stack.enter_async_context(local_provider.open())
            yield stream
