from __future__ import annotations

import uuid
from datetime import datetime

from pydantic import BaseModel, ConfigDict, Field


class AbuseCaseOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    user_id: uuid.UUID
    type: str
    status: str
    evidence: dict
    created_at: datetime
    resolved_at: datetime | None
    resolved_by: str | None
    resolution_note: str | None


class AbuseCaseListOut(BaseModel):
    items: list[AbuseCaseOut]
    total: int


class AbuseCaseActionIn(BaseModel):
    note: str


class InstitutionDomainIn(BaseModel):
    domain: str = Field(min_length=3, max_length=255)


class InstitutionDomainOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    domain: str
    enabled: bool
    added_by: str | None
    created_at: datetime
