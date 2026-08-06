from __future__ import annotations

import uuid
from datetime import date

from sqlalchemy import Boolean, Date, Integer
from sqlalchemy.dialects.postgresql import JSONB, UUID
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base, TimestampMixin, uuid_pk


class Preference(Base, TimestampMixin):
    """One row per user (US-3.3). Editable at any time; the feed re-filters
    on the next read rather than needing a background recompute for prefs
    alone.
    """

    __tablename__ = "preferences"

    id: Mapped[uuid.UUID] = uuid_pk()
    user_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), unique=True, index=True)

    role_families: Mapped[list] = mapped_column(JSONB, default=list)
    locations: Mapped[list] = mapped_column(JSONB, default=list)
    remote_ok: Mapped[bool] = mapped_column(Boolean, default=True)
    job_types: Mapped[list] = mapped_column(JSONB, default=list)

    min_compensation: Mapped[int | None] = mapped_column(Integer)
    max_compensation: Mapped[int | None] = mapped_column(Integer)

    availability_date: Mapped[date | None] = mapped_column(Date)
    relocate_ok: Mapped[bool] = mapped_column(Boolean, default=False)
