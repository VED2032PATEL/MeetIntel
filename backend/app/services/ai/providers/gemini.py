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

        return genai.Client(
            enterprise=False,
            api_key=self.settings.gemini_api_key.get_secret_value(),
            http_options=types.HttpOptions(
                base_url="https://generativelanguage.googleapis.com/",
                api_version="v1beta",
                timeout=self.settings.gemini_timeout_seconds * 1000,
                retry_options=types.HttpRetryOptions(attempts=1),
            ),
        )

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
            result = client.models.generate_content(
                model=self.settings.gemini_model, contents=prompt
            )
            if result.text is None:
                raise RuntimeError("Gemini returned no text.")
            return result.text

        return self.request("generation", scopes, generate)


class GeminiTranscribe(Gemini):
    def recognize(self, media, recording_id, duration_ms, options, progress):
        from app.services.transcription.cloud import recognize

        return recognize(self, media, recording_id, duration_ms, options, progress)

    def transcribe(self, media: Path) -> str:
        import av

        with av.open(str(media)) as container:
            if not container.streams.audio or any(
                stream.type != "audio" for stream in container.streams
            ):
                raise PolicyDenied(
                    "Extract an audio-only file locally before cloud transcription."
                )
            if container.duration is None or container.duration <= 0:
                raise PolicyDenied("Audio duration must be known before upload.")
            seconds = container.duration / av.time_base
        if seconds > 3600:
            raise ValueError(
                "Split recordings longer than one hour before cloud transcription."
            )

        raise PolicyDenied(
            "Start a recording transcription with explicit audio consent."
        )


class GeminiTranscribeLive(Gemini):
    @asynccontextmanager
    async def open(self, language=None):
        from google.genai import types

        usage_id = self.policy.reserve("live", {"live_audio"})
        with self.policy.measure(usage_id), self.client() as client:
            async with client.aio as aio:
                config = types.LiveConnectConfig(
                    response_modalities=["TEXT"],
                    input_audio_transcription=types.AudioTranscriptionConfig(
                        mode="VERBATIM", language_codes=[language] if language else []
                    ),
                )
                async with aio.live.connect(
                    model=self.settings.gemini_live_model, config=config
                ) as session:
                    stream = GeminiStream(session, self.policy, usage_id)
                    try:
                        yield stream
                    finally:
                        from sqlalchemy.orm import Session
                        from app.models import ProviderUsage

                        with Session(self.policy.engine) as db, db.begin():
                            row = db.get(ProviderUsage, usage_id)
                            row.reported_usage = dict(
                                row.reported_usage or {},
                                sent_seconds=stream.sent_bytes / 32000,
                            )


class GeminiStream:
    def __init__(self, session, policy, usage_id):
        self.session = session
        self.policy = policy
        self.usage_id = usage_id
        self.sent_bytes = 0

    async def send(self, pcm16: bytes):
        from google.genai import types

        if len(pcm16) % 2:
            raise ValueError("Expected complete 16-bit mono samples")
        self.policy.reserve("live", {"live_audio"}, len(pcm16) / 32000, self.usage_id)
        await self.session.send_realtime_input(
            audio=types.Blob(data=pcm16, mime_type="audio/pcm;rate=16000")
        )
        self.sent_bytes += len(pcm16)

    async def end_input(self):
        await self.session.send_realtime_input(audio_stream_end=True)

    async def events(self):
        while True:
            received = False
            async for message in self.session.receive():
                received = True
                metadata = getattr(message, "usage_metadata", None)
                if metadata:
                    from sqlalchemy.orm import Session
                    from app.models import ProviderUsage

                    with Session(self.policy.engine) as db, db.begin():
                        row = db.get(ProviderUsage, self.usage_id)
                        report = dict(row.reported_usage or {})
                        for key, value in (
                            ("input_tokens", metadata.prompt_token_count),
                            ("output_tokens", metadata.response_token_count),
                        ):
                            if value is not None:
                                report[key] = value
                        row.reported_usage = report
                content = message.server_content
                if content:
                    for kind, item in (
                        ("interim", content.interim_input_transcription),
                        ("final", content.input_transcription),
                    ):
                        if item and item.text:
                            yield kind, item.text, item.end_offset
                if message.go_away:
                    raise ConnectionError("Live service session ended.")
                if content and content.turn_complete:
                    yield "turn_end", "", None
            if not received:
                raise ConnectionError("The live service disconnected.")

    async def results(self):
        """Receive final transcripts for one turn. Call again for subsequent turns."""
        async for message in self.session.receive():
            content = message.server_content
            if (
                content
                and content.input_transcription
                and content.input_transcription.text
            ):
                yield content.input_transcription.text
