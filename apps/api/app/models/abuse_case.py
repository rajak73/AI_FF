from __future__ import annotations

import enum
import uuid
from datetime import datetime

from sqlalchemy import DateTime, Enum, ForeignKey, String, Text
from sqlalchemy.dialects.postgresql import JSONB, UUID
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base, TimestampMixin, uuid_pk


class AbuseCaseType(str, enum.Enum):
    duplicate_face = "duplicate_face"
    session_anomaly = "session_anomaly"
    liveness_review = "liveness_review"


class AbuseCaseStatus(str, enum.Enum):
    open = "open"
    blocked = "blocked"
    allowed = "allowed"


class AbuseCase(Base, TimestampMixin):
    """Manual-review queue for abuse signals (US-8.3): duplicate-face hits,
    session anomalies and repeated liveness failures. Admins resolve each
    case with block/allow; every action is audit-logged by the admin router.
    """

    __tablename__ = "abuse_cases"

    id: Mapped[uuid.UUID] = uuid_pk()
    user_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("users.id", ondelete="CASCADE"), index=True
    )

    type: Mapped[AbuseCaseType] = mapped_column(Enum(AbuseCaseType, name="abuse_case_type"))
    status: Mapped[AbuseCaseStatus] = mapped_column(
        Enum(AbuseCaseStatus, name="abuse_case_status"), default=AbuseCaseStatus.open
    )
    evidence: Mapped[dict] = mapped_column(JSONB, default=dict)

    resolved_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    resolved_by: Mapped[str | None] = mapped_column(String(255))
    resolution_note: Mapped[str | None] = mapped_column(Text)
