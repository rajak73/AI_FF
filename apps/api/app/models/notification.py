from __future__ import annotations

import enum
import uuid
from datetime import datetime

from sqlalchemy import DateTime, Enum, ForeignKey, Index, text
from sqlalchemy.dialects.postgresql import JSONB, UUID
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base, TimestampMixin, uuid_pk


class NotificationKind(str, enum.Enum):
    strong_match = "strong_match"
    digest = "digest"
    deadline_t3 = "deadline_t3"
    deadline_t1 = "deadline_t1"


class NotificationChannel(str, enum.Enum):
    push = "push"
    email = "email"
    whatsapp = "whatsapp"


class NotificationStatus(str, enum.Enum):
    queued = "queued"
    sent = "sent"
    failed = "failed"


class Notification(Base, TimestampMixin):
    """Outbound alert record (US-6.3/6.4), one row per user × kind × channel.

    Job-scoped kinds (strong_match, deadline_*) are deduped by the partial
    unique index below — senders INSERT ... ON CONFLICT DO NOTHING (or catch
    IntegrityError) so a job never alerts the same user twice per channel.
    """

    __tablename__ = "notifications"
    __table_args__ = (
        Index(
            "uq_notifications_user_kind_job_channel",
            "user_id",
            "kind",
            "job_id",
            "channel",
            unique=True,
            postgresql_where=text("job_id IS NOT NULL"),
        ),
    )

    id: Mapped[uuid.UUID] = uuid_pk()
    user_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("users.id", ondelete="CASCADE"), index=True
    )

    kind: Mapped[NotificationKind] = mapped_column(
        Enum(NotificationKind, name="notification_kind")
    )
    channel: Mapped[NotificationChannel] = mapped_column(
        Enum(NotificationChannel, name="notification_channel")
    )
    payload: Mapped[dict] = mapped_column(JSONB, default=dict)
    job_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("jobs.id", ondelete="CASCADE"), nullable=True
    )
    status: Mapped[NotificationStatus] = mapped_column(
        Enum(NotificationStatus, name="notification_status"), default=NotificationStatus.queued
    )
    sent_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
