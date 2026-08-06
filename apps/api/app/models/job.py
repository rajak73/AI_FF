from __future__ import annotations

import enum
import uuid
from datetime import date, datetime

from sqlalchemy import Date, DateTime, Enum, ForeignKey, Integer, String, Text
from sqlalchemy.dialects.postgresql import JSONB, UUID
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base, TimestampMixin, uuid_pk


class RemoteType(str, enum.Enum):
    onsite = "onsite"
    hybrid = "hybrid"
    remote = "remote"


class JobType(str, enum.Enum):
    full_time = "full_time"
    internship = "internship"
    part_time = "part_time"
    apprenticeship = "apprenticeship"


class JobStatus(str, enum.Enum):
    live = "live"
    quarantined = "quarantined"
    expired = "expired"


class Job(Base, TimestampMixin):
    """Per BRD §9.1. `first_seen_at`/`last_seen_at` drive expiry (US-4.4
    AC1): a job missing from a source's latest fetch, or past `last_seen_at`
    + a grace window, is expired by the ingestion pipeline.
    """

    __tablename__ = "jobs"

    id: Mapped[uuid.UUID] = uuid_pk()
    company_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("companies.id", ondelete="CASCADE"), index=True
    )

    title: Mapped[str] = mapped_column(String(500))
    normalised_title: Mapped[str] = mapped_column(String(500), index=True)
    description_raw: Mapped[str] = mapped_column(Text)
    responsibilities: Mapped[list] = mapped_column(JSONB, default=list)

    location: Mapped[list] = mapped_column(JSONB, default=list)
    remote_type: Mapped[RemoteType] = mapped_column(
        Enum(RemoteType, name="remote_type"), default=RemoteType.onsite
    )
    job_type: Mapped[JobType] = mapped_column(
        Enum(JobType, name="job_type"), default=JobType.full_time
    )

    experience_min: Mapped[int | None] = mapped_column(Integer)
    experience_max: Mapped[int | None] = mapped_column(Integer)

    compensation_min: Mapped[int | None] = mapped_column(Integer)
    compensation_max: Mapped[int | None] = mapped_column(Integer)
    compensation_currency: Mapped[str | None] = mapped_column(String(10))
    compensation_period: Mapped[str | None] = mapped_column(String(20))

    deadline: Mapped[date | None] = mapped_column(Date)
    apply_method: Mapped[str | None] = mapped_column(String(50))
    apply_url: Mapped[str | None] = mapped_column(String(1024))

    status: Mapped[JobStatus] = mapped_column(Enum(JobStatus, name="job_status"), default=JobStatus.live)

    first_seen_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    last_seen_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
