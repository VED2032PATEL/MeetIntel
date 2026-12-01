from pathlib import Path

import httpx


class FasterWhisper:
    def __init__(self, settings, resources):
        self.settings = settings
        self.resources = resources

    def transcribe(self, media: Path) -> str:
        from faster_whisper import WhisperModel

        def run(device):
            model = WhisperModel(
                self.settings.whisper_model, device=device,
                compute_type=self.settings.whisper_cpu_compute_type if device == "cpu" else "int8_float16",
                local_files_only=True, download_root=str(self.settings.data_dir / "models"),
            )
            segments, _ = model.transcribe(str(media), beam_size=1, word_timestamps=True)
            return " ".join(segment.text.strip() for segment in segments).strip()

        with self.resources.acquire():
            device = self.settings.whisper_device
            if device == "cpu":
                return run("cpu")
            try:
                return run("cuda")
            except (RuntimeError, OSError):
                if not self.settings.enable_cpu_fallback:
                    raise
            return run("cpu")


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
