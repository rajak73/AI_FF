from __future__ import annotations

import enum
import uuid

from sqlalchemy import Boolean, Enum, ForeignKey, String
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base, TimestampMixin, uuid_pk


class EligibilityRuleType(str, enum.Enum):
    degree = "degree"
    branch = "branch"
    year = "year"
    min_marks = "min_marks"
    experience = "experience"
    other = "other"


class JobEligibility(Base, TimestampMixin):
    """Populated by `app.services.ingestion.eligibility` during ingestion
    normalisation, consumed by the matching engine (P2, US-5.3) for
    hard-eligibility gating.
    """

    __tablename__ = "job_eligibility"

    id: Mapped[uuid.UUID] = uuid_pk()
    job_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("jobs.id", ondelete="CASCADE"), index=True
    )

    rule_type: Mapped[EligibilityRuleType] = mapped_column(
        Enum(EligibilityRuleType, name="eligibility_rule_type")
    )
    rule_value: Mapped[str] = mapped_column(String(255))
    is_hard: Mapped[bool] = mapped_column(Boolean, default=False)
