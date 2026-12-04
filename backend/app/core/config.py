from pathlib import Path
from typing import Literal
from urllib.parse import urlsplit

from pydantic import Field, SecretStr, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict
from sqlalchemy.engine import make_url

ROOT = Path(__file__).resolve().parents[3]


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=ROOT / "backend/.env", env_ignore_empty=True, extra="ignore",
        hide_input_in_errors=True,
    )
    app_env: str = "development"
    host: str = "127.0.0.1"
    port: int = Field(8000, gt=0, le=65535)
    data_dir: Path = ROOT / "data"
    database_url: str = "sqlite:///./data/meetintel.db"
    ai_provider: Literal["offline", "online", "automatic"] = "offline"
    transcription_provider: Literal["local", "gemini", "auto"] = "local"
    live_transcription_provider: Literal["local", "gemini", "auto"] = "local"
    allow_cloud_processing: bool = False
    allow_cloud_text: bool = False
    allow_cloud_audio: bool = False
    allow_cloud_live_audio: bool = False
    allow_cloud_documents: bool = False
    allow_paid_api: bool = False
    gemini_api_key: SecretStr = SecretStr("")
    gemini_model: str = "gemini-3.5-flash-lite"
    gemini_transcription_model: str = "gemini-3.5-transcribe"
    gemini_live_model: str = "gemini-3.5-transcribe-live"
    gemini_timeout_seconds: int = Field(90, gt=0)
    gemini_max_retries: int = Field(2, ge=0)
    gemini_chunk_seconds: int = Field(600, ge=10, le=1740)
    gemini_overlap_seconds: int = Field(2, ge=1, le=5)
    gemini_max_concurrent_jobs: int = Field(1, ge=1, le=8)
    max_recording_seconds: int = Field(43200, ge=1, le=86400)
    gemini_max_requests_per_minute: int | None = Field(None, gt=0)
    gemini_max_requests_per_day: int | None = Field(None, gt=0)
    gemini_max_audio_minutes_per_day: int | None = Field(None, gt=0)
    gemini_max_live_minutes_per_day: int | None = Field(None, gt=0)
    ollama_base_url: str = "http://127.0.0.1:11434"
    ollama_model: Literal["qwen3:1.7b"] = "qwen3:1.7b"
    ollama_context_length: int = Field(4096, gt=0)
    whisper_model: str = "base"
    whisper_cache_dir: Path | None = None

    @property
    def model_cache(self):
        return (ROOT / self.whisper_cache_dir).resolve() if self.whisper_cache_dir else self.data_dir / "models"
    whisper_device: Literal["auto", "cpu", "cuda"] = "auto"
    whisper_cpu_compute_type: str = "int8"
    whisper_live_model: Literal["tiny", "base"] = "tiny"
    live_window_seconds: int = Field(5, ge=2, le=15)
    live_overlap_ms: int = Field(700, ge=100, le=1500)
    live_frame_ms: int = Field(100, ge=64, le=128)
    gemini_live_session_minutes: int = Field(10, ge=1, le=10)
    enable_cpu_fallback: bool = True
    hf_token: SecretStr = SecretStr("")
    enable_diarization: bool = False
    max_upload_size_mb: int = Field(500, gt=0)
    max_document_size_mb: int = Field(50, gt=0)
    max_concurrent_ai_jobs: int = Field(1, ge=1, le=1)
    app_timezone: str = "Asia/Kolkata"
    output_language: Literal["English","Hindi"] = "English"
    speech_language: Literal["auto","en","hi"] = "auto"
    # Set only after checking the project's tier in Google AI Studio.
    gemini_free_tier_confirmed: bool = False

    @field_validator("allow_paid_api")
    @classmethod
    def free_tier_only(cls, value: bool) -> bool:
        if value:
            raise ValueError("MeetIntel requires a free-tier project")
        return value

    @field_validator("ollama_base_url")
    @classmethod
    def loopback_only(cls, value: str) -> str:
        url = urlsplit(value)
        if url.scheme != "http" or url.hostname not in {"127.0.0.1", "::1", "localhost"} or url.username or url.password or url.query or url.fragment or url.path.strip("/"):
            raise ValueError("Ollama requires a loopback HTTP origin")
        return value.rstrip("/")

    @field_validator("data_dir")
    @classmethod
    def resolve_data(cls, value: Path) -> Path:
        return (ROOT / value).resolve()

    @field_validator("database_url")
    @classmethod
    def resolve_db(cls, value: str) -> str:
        url = make_url(value)
        if url.drivername != "sqlite" or not url.database or url.database == ":memory:" or url.query:
            raise ValueError("A persistent SQLite file is required")
        return str(url.set(database=str((ROOT / url.database).resolve())))
