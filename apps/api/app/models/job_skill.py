from __future__ import annotations

import enum
import uuid

from sqlalchemy import Enum, Float, ForeignKey, UniqueConstraint
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base, TimestampMixin, uuid_pk


class RequirementType(str, enum.Enum):
    required = "required"
    preferred = "preferred"


class RequirementConfidence(str, enum.Enum):
    high = "high"
    low = "low"


class JobSkill(Base, TimestampMixin):
    __tablename__ = "job_skills"
    __table_args__ = (UniqueConstraint("job_id", "skill_id", name="uq_job_skills_job_skill"),)

    id: Mapped[uuid.UUID] = uuid_pk()
    job_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("jobs.id", ondelete="CASCADE"), index=True
    )
    skill_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("skills.id", ondelete="CASCADE"), index=True
    )

    requirement_type: Mapped[RequirementType] = mapped_column(
        Enum(RequirementType, name="requirement_type"), default=RequirementType.preferred
    )
    weight: Mapped[float] = mapped_column(Float, default=1.0)
    requirement_confidence: Mapped[RequirementConfidence] = mapped_column(
        Enum(RequirementConfidence, name="requirement_confidence"),
        default=RequirementConfidence.low,
    )
