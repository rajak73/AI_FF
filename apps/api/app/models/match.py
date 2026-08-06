from __future__ import annotations

import enum
import uuid
from datetime import datetime

from sqlalchemy import DateTime, Enum, Float, ForeignKey, String, UniqueConstraint
from sqlalchemy.dialects.postgresql import JSONB, UUID
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base, uuid_pk

MODEL_VERSION = "p2-v1"


class MatchBucket(str, enum.Enum):
    strong = "strong"
    good = "good"
    stretch = "stretch"
    weak = "weak"


class Match(Base):
    """Materialised, not computed per-request (BRD §9.2) — recomputed by
    the RQ worker on profile change and on a nightly/ingestion-triggered
    full recompute, never inline in a request handler.
    """

    __tablename__ = "matches"
    __table_args__ = (UniqueConstraint("user_id", "job_id", name="uq_matches_user_job"),)

    id: Mapped[uuid.UUID] = uuid_pk()
    user_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("users.id", ondelete="CASCADE"), index=True
    )
    job_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("jobs.id", ondelete="CASCADE"), index=True
    )

    score: Mapped[float] = mapped_column(Float)
    bucket: Mapped[MatchBucket] = mapped_column(Enum(MatchBucket, name="match_bucket"))
    breakdown_json: Mapped[dict] = mapped_column(JSONB, default=dict)
    model_version: Mapped[str] = mapped_column(String(50), default=MODEL_VERSION)
    computed_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
