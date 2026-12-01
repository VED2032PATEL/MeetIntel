from pathlib import Path
from types import SimpleNamespace
import sys
from contextlib import nullcontext

import pytest
from pydantic import ValidationError

from app.core.config import Settings
from app.core.resources import ResourceManager
from app.services.ai.policy import PolicyDenied, ProviderPolicy
from app.services.ai.providers.gemini import GeminiTranscribe
from app.services.ai.providers.local import FasterWhisper


def test_whisper_falls_back_when_lazy_gpu_iteration_fails(settings, tmp_path, monkeypatch):
    devices = []

    class Model:
        def __init__(self, model, *, device, compute_type, local_files_only, download_root):
            assert local_files_only
            devices.append(device)
            self.device = device
            if device == "cpu":
                assert compute_type == "int8"

        def transcribe(self, path, **options):
            def segments():
                if self.device == "cuda":
                    raise RuntimeError("Test GPU unavailable")
                yield SimpleNamespace(text=" test phrase ")
            return segments(), None

    monkeypatch.setitem(sys.modules, "faster_whisper", SimpleNamespace(WhisperModel=Model))
    settings.whisper_model = str(tmp_path)
    (tmp_path / "tokenizer.json").write_text("{}", encoding="utf-8")
    adapter = FasterWhisper(settings, ResourceManager(tmp_path))
    assert adapter.transcribe(Path("synthetic.wav")) == "test phrase"
    assert devices == ["cuda", "cpu"]


def test_incomplete_cached_model_cannot_download_tokenizer(settings, tmp_path):
    settings.whisper_model = str(tmp_path)
    adapter = FasterWhisper(settings, ResourceManager(tmp_path))
    with pytest.raises(FileNotFoundError, match="tokenizer.json"):
        adapter.model_directory()


def test_audio_consent_cannot_send_video(settings, engine, monkeypatch):
    streams = type("Streams", (list,), {"audio": [object()]})
    media = SimpleNamespace(streams=streams([SimpleNamespace(type="video")]))
    monkeypatch.setitem(sys.modules, "av", SimpleNamespace(open=lambda _: nullcontext(media)))
    adapter = GeminiTranscribe(ProviderPolicy(settings, engine))
    with pytest.raises(PolicyDenied, match="audio-only"):
        adapter.transcribe(Path("test-video.mp4"))


@pytest.mark.parametrize("overrides", [
    {"ollama_base_url": "https://elsewhere.example"},
    {"ollama_model": "cloud-model:latest"},
    {"allow_paid_api": True},
    {"max_concurrent_ai_jobs": 2},
])
def test_local_and_budget_constraints(settings, overrides):
    with pytest.raises(ValidationError):
        Settings(_env_file=None, **overrides)
