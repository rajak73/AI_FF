from __future__ import annotations

import uuid
from datetime import datetime

from pydantic import BaseModel, ConfigDict

from app.schemas.job import JobOut


class MatchOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    job_id: uuid.UUID
    score: float
    bucket: str
    breakdown_json: dict
    computed_at: datetime


class FeedItemOut(BaseModel):
    job: JobOut
    match: MatchOut | None
    is_new: bool
    is_saved: bool


class FeedOut(BaseModel):
    items: list[FeedItemOut]
    total: int


class SavedJobOut(BaseModel):
    job: JobOut
    saved_at: datetime
