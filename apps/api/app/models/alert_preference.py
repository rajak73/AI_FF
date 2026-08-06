from __future__ import annotations

import enum
import uuid

from sqlalchemy import Enum, ForeignKey, String
from sqlalchemy.dialects.postgresql import JSONB, UUID
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base, TimestampMixin, uuid_pk


class AlertFrequency(str, enum.Enum):
    instant = "instant"
    daily = "daily"
    weekly = "weekly"
    off = "off"


def _default_channels() -> dict:
    return {"email": True, "push": False, "whatsapp": False}


class AlertPreference(Base, TimestampMixin):
    """Per-user alert settings (US-6.3), 1:1 with users. Row is auto-created
    with defaults (daily, email-only) on first read/write of preferences.
    """

    __tablename__ = "alert_preferences"

    id: Mapped[uuid.UUID] = uuid_pk()
    user_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("users.id", ondelete="CASCADE"), unique=True, index=True
    )

    frequency: Mapped[AlertFrequency] = mapped_column(
        Enum(AlertFrequency, name="alert_frequency"), default=AlertFrequency.daily
    )
    channels: Mapped[dict] = mapped_column(JSONB, default=_default_channels)
    # One-tap unsubscribe from email (AC3) — no auth, token is the credential.
    unsubscribe_token: Mapped[str] = mapped_column(String(64), unique=True, index=True)
