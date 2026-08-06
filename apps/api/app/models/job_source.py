from __future__ import annotations

import uuid
from datetime import datetime

from sqlalchemy import Boolean, DateTime, ForeignKey, String, UniqueConstraint
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base, TimestampMixin, uuid_pk


class JobSource(Base, TimestampMixin):
    """Tracks every source a (deduped) job was seen on (US-4.3 AC2) — the
    merged job keeps all source URLs, with the most authoritative one
    flagged `is_primary`.

    `external_id` (the connector's own job id, e.g. Greenhouse's job id) is
    the key for idempotent re-fetch from the *same* source: a repeat fetch
    must always recognise "this job again" by construction, not by fuzzy
    description matching, which is for cross-source duplicate detection
    only and can drift (a text-cleaning change or a minor JD edit can drop
    two fetches of the identical job below the similarity threshold).
    """

    __tablename__ = "job_sources"
    __table_args__ = (
        UniqueConstraint("source_id", "external_id", name="uq_job_sources_source_external_id"),
    )

    id: Mapped[uuid.UUID] = uuid_pk()
    job_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("jobs.id", ondelete="CASCADE"), index=True
    )
    source_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("sources.id", ondelete="CASCADE"), index=True
    )
    external_id: Mapped[str] = mapped_column(String(255), index=True)

    source_url: Mapped[str] = mapped_column(String(1024))
    fetched_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    is_primary: Mapped[bool] = mapped_column(Boolean, default=False)
