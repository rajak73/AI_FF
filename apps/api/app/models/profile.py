from __future__ import annotations

import uuid

from sqlalchemy import Integer, String
from sqlalchemy.dialects.postgresql import JSONB, UUID
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base, TimestampMixin, uuid_pk


class Profile(Base, TimestampMixin):
    """Per BRD §9.1. Resume parsing, skill extraction, and the
    profile-strength meter (EPIC 3) landed in Phase P1 — this table exists
    so signup can create an empty profile row for every new user.
    """

    __tablename__ = "profiles"

    id: Mapped[uuid.UUID] = uuid_pk()
    user_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), unique=True, index=True
    )

    full_name: Mapped[str | None] = mapped_column(String(255))
    dob_year: Mapped[int | None] = mapped_column(Integer)

    education: Mapped[list | None] = mapped_column(JSONB, default=list)
    experience: Mapped[list | None] = mapped_column(JSONB, default=list)
    projects: Mapped[list | None] = mapped_column(JSONB, default=list)
    certifications: Mapped[list | None] = mapped_column(JSONB, default=list)
    languages: Mapped[list | None] = mapped_column(JSONB, default=list)

    resume_ref: Mapped[str | None] = mapped_column(String(512))
    profile_strength: Mapped[int] = mapped_column(Integer, default=0)

    # Self-reported rather than parsed from free-text experience entries —
    # P1's resume parser doesn't reliably capture start/end dates, and this
    # is what the matching engine's experience-fit stage (P2) needs.
    total_experience_years: Mapped[int | None] = mapped_column(Integer)
