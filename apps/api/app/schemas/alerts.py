from __future__ import annotations

import uuid
from datetime import datetime

from pydantic import BaseModel, ConfigDict

from app.models.alert_preference import AlertFrequency


class AlertChannels(BaseModel):
    push: bool = False
    email: bool = True
    whatsapp: bool = False


class AlertPreferencesIn(BaseModel):
    frequency: AlertFrequency
    channels: AlertChannels


class AlertPreferencesOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    frequency: AlertFrequency
    channels: AlertChannels


class NotificationOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    kind: str
    channel: str
    payload: dict
    job_id: uuid.UUID | None
    status: str
    created_at: datetime


class NotificationListOut(BaseModel):
    items: list[NotificationOut]
    total: int
