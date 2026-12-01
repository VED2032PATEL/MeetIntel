from pathlib import Path

import httpx

from app.core.config import ROOT


class FasterWhisper:
    def __init__(self, settings, resources):
        self.settings = settings
        self.resources = resources

    def model_directory(self, selection=None):
        selection = selection or self.settings.whisper_model
        directory = (ROOT / selection).resolve()
        if not directory.is_dir():
            from faster_whisper.utils import download_model

            directory = Path(download_model(
                selection, cache_dir=str(self.settings.model_cache),
                local_files_only=True,
            ))
        # Upstream fetches a tokenizer remotely if a converted model omits this file.
        if not (directory / "tokenizer.json").is_file():
            raise FileNotFoundError("The local model requires a tokenizer.json file.")
        return directory

    def transcribe(self, media: Path) -> str:
        from faster_whisper import WhisperModel

        def run(directory, device):
            model = WhisperModel(
                str(directory), device=device,
                compute_type=self.settings.whisper_cpu_compute_type if device == "cpu" else "int8_float16",
                local_files_only=True, download_root=str(self.settings.data_dir / "models"),
            )
            segments, _ = model.transcribe(str(media), beam_size=1, word_timestamps=True)
            return " ".join(segment.text.strip() for segment in segments).strip()

        with self.resources.acquire():
            directory = self.model_directory()
            device = self.settings.whisper_device
            if device == "cpu":
                return run(directory, "cpu")
            try:
                return run(directory, "cuda")
            except (RuntimeError, OSError, ValueError):
                if not self.settings.enable_cpu_fallback:
                    raise
            return run(directory, "cpu")

    def recognize(self, media, recording_id, duration_ms, options, progress):
        from app.services.transcription.whisper import recognize
        return recognize(self, media, recording_id, duration_ms, options, progress)


class Ollama:
    def __init__(self, settings, resources):
        self.settings = settings
        self.resources = resources

    def generate(self, prompt: str, scopes: frozenset[str]) -> str:
        with self.resources.acquire(), httpx.Client(trust_env=False, timeout=120) as client:
            response = client.post(f"{self.settings.ollama_base_url}/api/generate", json={
                "model": self.settings.ollama_model, "prompt": prompt, "stream": False,
                "keep_alive": 0, "options": {"num_ctx": self.settings.ollama_context_length},
            })
            response.raise_for_status()
            return response.json()["response"]
