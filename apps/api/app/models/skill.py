from __future__ import annotations

import enum
import uuid

from sqlalchemy import Enum, String, false
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base, TimestampMixin, uuid_pk


class SkillStatus(str, enum.Enum):
    canonical = "canonical"
    pending_review = "pending_review"


class Skill(Base, TimestampMixin):
    """Domain-agnostic taxonomy node (BRD §3.3 — not software-only). Rows
    created from unmapped free text land as `pending_review` (US-3.2 AC2)
    rather than being dropped; an admin promotes them via US-8.5.
    """

    __tablename__ = "skills"

    id: Mapped[uuid.UUID] = uuid_pk()
    canonical_name: Mapped[str] = mapped_column(String(255), unique=True, index=True)
    aliases: Mapped[list] = mapped_column(JSONB, default=list)
    match_case: Mapped[bool] = mapped_column(default=False, server_default=false())
    domain: Mapped[str | None] = mapped_column(String(100))
    status: Mapped[SkillStatus] = mapped_column(
        Enum(SkillStatus, name="skill_status"), default=SkillStatus.canonical
    )
