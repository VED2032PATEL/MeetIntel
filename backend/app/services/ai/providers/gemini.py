from contextlib import asynccontextmanager
from pathlib import Path

from app.services.ai.policy import PolicyDenied


class Gemini:
    def __init__(self, policy):
        self.policy = policy
        self.settings = policy.settings

    def client(self):
        from google import genai
        from google.genai import types

        return genai.Client(enterprise=False, api_key=self.settings.gemini_api_key.get_secret_value(),
                            http_options=types.HttpOptions(
                                base_url="https://generativelanguage.googleapis.com/",
                                api_version="v1beta", timeout=self.settings.gemini_timeout_seconds * 1000,
                                retry_options=types.HttpRetryOptions(attempts=1),
                            ))

    def request(self, service, scopes, call, seconds=0):
        # Reserve every model attempt; SDK-level retries are disabled.
        from google.genai.errors import ServerError

        for attempt in range(self.settings.gemini_max_retries + 1):
            self.policy.reserve(service, scopes, seconds)
            try:
                with self.client() as client:
                    return call(client)
            except ServerError:
                if attempt == self.settings.gemini_max_retries:
                    raise RuntimeError("Gemini service unavailable.") from None


class GeminiFlashLite(Gemini):
    def generate(self, prompt: str, scopes: frozenset[str]) -> str:
        def generate(client):
            result = client.models.generate_content(model=self.settings.gemini_model, contents=prompt)
            if result.text is None:
                raise RuntimeError("Gemini returned no text.")
            return result.text

        return self.request("generation", scopes, generate)


class GeminiTranscribe(Gemini):
    def transcribe(self, media: Path) -> str:
        import av

        with av.open(str(media)) as container:
            if not container.streams.audio or any(stream.type != "audio" for stream in container.streams):
                raise PolicyDenied("Extract an audio-only file locally before cloud transcription.")
            if container.duration is None or container.duration <= 0:
                raise PolicyDenied("Audio duration must be known before upload.")
            seconds = container.duration / av.time_base
        if seconds > 3600:
            raise ValueError("Split recordings longer than one hour before cloud transcription.")

        def transcribe(client):
            uploaded = client.files.upload(file=str(media))
            try:
                result = client.interactions.create(model=self.settings.gemini_transcription_model,
                                                    input=[uploaded], store=False)
                if result.output_text is None:
                    raise RuntimeError("Gemini returned no transcript.")
                return result.output_text
            finally:
                client.files.delete(name=uploaded.name)

        return self.request("batch", {"audio"}, transcribe, seconds)


class GeminiTranscribeLive(Gemini):
    @asynccontextmanager
    async def open(self):
        from google.genai import types

        usage_id = self.policy.reserve("live", {"live_audio"})
        with self.client() as client:
            async with client.aio as aio:
                config = types.LiveConnectConfig(response_modalities=["TEXT"],
                                                 input_audio_transcription=types.AudioTranscriptionConfig())
                async with aio.live.connect(model=self.settings.gemini_live_model, config=config) as session:
                    yield GeminiStream(session, self.policy, usage_id)


class GeminiStream:
    def __init__(self, session, policy, usage_id):
        self.session = session
        self.policy = policy
        self.usage_id = usage_id

    async def send(self, pcm16: bytes):
        from google.genai import types

        if len(pcm16) % 2:
            raise ValueError("Expected complete 16-bit mono samples")
        self.policy.reserve("live", {"live_audio"}, len(pcm16) / 32000, self.usage_id)
        await self.session.send_realtime_input(audio=types.Blob(data=pcm16, mime_type="audio/pcm;rate=16000"))

    async def end_input(self):
        await self.session.send_realtime_input(audio_stream_end=True)

    async def results(self):
        """Receive final transcripts for one turn. Call again for subsequent turns."""
        async for message in self.session.receive():
            content = message.server_content
            if content and content.input_transcription and content.input_transcription.text:
                yield content.input_transcription.text
