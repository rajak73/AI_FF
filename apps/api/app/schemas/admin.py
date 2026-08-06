from __future__ import annotations

import uuid
from datetime import datetime

from pydantic import BaseModel, ConfigDict


class SourceOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    name: str
    type: str
    status: str
    health: str
    consecutive_failures: int
    last_run_at: datetime | None
    last_error: str | None


class SourceRunOut(BaseModel):
    status: str
    fetched: int | None = None
    upserted: int | None = None
    expired: int | None = None
    error: str | None = None


class SkillPendingOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    canonical_name: str
    domain: str | None


class JobModerationOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    title: str
    company_id: uuid.UUID
    status: str
    first_seen_at: datetime
