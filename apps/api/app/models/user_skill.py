from __future__ import annotations

import enum
import uuid

from sqlalchemy import Enum, ForeignKey, UniqueConstraint
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base, TimestampMixin, uuid_pk


class Proficiency(str, enum.Enum):
    beginner = "beginner"
    intermediate = "intermediate"
    advanced = "advanced"


class EvidenceType(str, enum.Enum):
    project = "project"
    work = "work"
    certification = "certification"
    none = "none"


class SkillSource(str, enum.Enum):
    resume = "resume"
    manual = "manual"
    inferred = "inferred"


class UserSkill(Base, TimestampMixin):
    __tablename__ = "user_skills"
    __table_args__ = (UniqueConstraint("user_id", "skill_id", name="uq_user_skills_user_skill"),)

    id: Mapped[uuid.UUID] = uuid_pk()
    user_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("users.id", ondelete="CASCADE"), index=True
    )
    skill_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("skills.id", ondelete="CASCADE"), index=True
    )

    proficiency: Mapped[Proficiency] = mapped_column(
        Enum(Proficiency, name="proficiency"), default=Proficiency.beginner
    )
    evidence_type: Mapped[EvidenceType] = mapped_column(
        Enum(EvidenceType, name="evidence_type"), default=EvidenceType.none
    )
    source: Mapped[SkillSource] = mapped_column(
        Enum(SkillSource, name="skill_source"), default=SkillSource.manual
    )
