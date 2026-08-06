from __future__ import annotations

import uuid
from datetime import date, datetime

from pydantic import BaseModel, ConfigDict


class JobOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    company_id: uuid.UUID
    title: str
    description_raw: str
    responsibilities: list
    location: list
    remote_type: str
    job_type: str
    experience_min: int | None
    experience_max: int | None
    compensation_min: int | None
    compensation_max: int | None
    deadline: date | None
    apply_url: str | None
    status: str
    first_seen_at: datetime
    last_seen_at: datetime


class JobListOut(BaseModel):
    items: list[JobOut]
    total: int
