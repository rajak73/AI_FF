from __future__ import annotations

import enum
import uuid
from datetime import datetime

from pgvector.sqlalchemy import Vector
from sqlalchemy import DateTime, Enum, ForeignKey, Integer, String
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base, TimestampMixin, uuid_pk


class VerificationLevel(str, enum.Enum):
    unverified = "unverified"
    phone_verified = "phone_verified"
    liveness_verified = "liveness_verified"


class LivenessStatus(str, enum.Enum):
    not_started = "not_started"
    pending = "pending"
    passed = "passed"
    failed = "failed"


class Identity(Base, TimestampMixin):
    """EPIC 2 identity verification: liveness + face-embedding dedupe (P3).

    Originally a P0 stub; P3 adds the pgvector embedding, selfie retention
    and biometric-consent columns used by the verification flow (US-2.1/2.2).
    """

    __tablename__ = "identities"

    id: Mapped[uuid.UUID] = uuid_pk()
    user_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("users.id", ondelete="CASCADE"), unique=True
    )

    liveness_status: Mapped[LivenessStatus] = mapped_column(
        Enum(LivenessStatus, name="liveness_status"), default=LivenessStatus.not_started
    )
    verification_level: Mapped[VerificationLevel] = mapped_column(
        Enum(VerificationLevel, name="verification_level"), default=VerificationLevel.unverified
    )
    institution_verified: Mapped[bool] = mapped_column(default=False)

    # P3 (US-2.1/US-2.2): pgvector-backed face dedupe + selfie retention.
    face_embedding: Mapped[list[float] | None] = mapped_column(Vector(128), nullable=True)
    selfie_ref: Mapped[str | None] = mapped_column(String(512))
    selfie_retention_expires_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    liveness_attempts: Mapped[int] = mapped_column(Integer, default=0)
    # DPDP §12.1: explicit separate biometric consent recorded before any capture.
    consent_biometric_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))

    reviewed_by: Mapped[str | None] = mapped_column(String(255))
