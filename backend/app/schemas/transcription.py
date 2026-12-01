from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator


class TranscriptionOptions(BaseModel):
    model_config = ConfigDict(extra="forbid")
    provider: Literal["local", "cloud", "automatic"] = "local"
    model: Literal["tiny", "base", "small"] = "base"
    device: Literal["auto", "cpu", "cuda"] = "auto"
    language: Literal["auto", "en", "hi", "hinglish"] = "auto"
    cloud_consent: bool = False
    diarization: bool = True
    beam_size: int = Field(1, ge=1, le=5)
    vad: bool = True


class Interval(BaseModel):
    start_ms: int = Field(ge=0)
    end_ms: int = Field(ge=0)
    text: str
    speaker: str | None = None

    @model_validator(mode="after")
    def validate_end(self):
        if self.end_ms < self.start_ms:
            raise ValueError("Invalid timestamp interval")
        return self


class TranscriptSegment(Interval):
    words: list[Interval] = Field(default_factory=list)

    @model_validator(mode="after")
    def check_words(self):
        previous = self.start_ms
        for word in self.words:
            if word.start_ms < previous or word.end_ms > self.end_ms:
                raise ValueError(
                    "Word timestamps must be ordered and inside the segment"
                )
            previous = word.start_ms
        return self


class TranscriptResult(BaseModel):
    recording_id: int
    provider: Literal["faster-whisper", "gemini"]
    model: str
    language: str | None
    duration_ms: int = Field(gt=0)
    text: str
    segments: list[TranscriptSegment]
    processing_seconds: float = Field(ge=0, allow_inf_nan=False)
    device: str | None = None
    compute_type: str | None = None
    fallback_reason: str | None = None
    warnings: list[str] = Field(default_factory=list)
    status: Literal["completed", "needs_review"] = "completed"

    @model_validator(mode="after")
    def check_timeline(self):
        previous = 0
        for segment in self.segments:
            if segment.start_ms < previous or segment.end_ms > self.duration_ms:
                raise ValueError("Segment timestamps exceed the recording timeline")
            previous = segment.start_ms
        return self
