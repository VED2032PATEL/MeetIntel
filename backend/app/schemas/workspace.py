from datetime import datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict, StrictBool


class JobView(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: int
    recording_id: int | None
    kind: str
    state: Literal["queued", "processing", "completed", "failed", "interrupted", "cancelled"]
    progress: int
    attempts: int
    max_attempts: int
    error: str | None
    created_at: datetime
    started_at: datetime | None
    finished_at: datetime | None


class Grant(BaseModel):
    allowed: StrictBool
