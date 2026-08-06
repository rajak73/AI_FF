from __future__ import annotations

import uuid

from sqlalchemy import Boolean, String
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base, TimestampMixin, uuid_pk


class InstitutionDomain(Base, TimestampMixin):
    """Admin-managed allowlist of institutional email domains (US-2.3).
    Domains are stored lowercase; the verification service matches the
    requester's email domain against enabled rows only.
    """

    __tablename__ = "institution_domains"

    id: Mapped[uuid.UUID] = uuid_pk()
    domain: Mapped[str] = mapped_column(String(255), unique=True, index=True)
    enabled: Mapped[bool] = mapped_column(Boolean, default=True)
    added_by: Mapped[str | None] = mapped_column(String(255))
