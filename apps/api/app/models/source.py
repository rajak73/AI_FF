from __future__ import annotations

import enum
import uuid
from datetime import datetime

from sqlalchemy import DateTime, Enum, String
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base, TimestampMixin, uuid_pk


class SourceType(str, enum.Enum):
    greenhouse = "greenhouse"
    lever = "lever"
    ashby = "ashby"
    government = "government"
    company_direct = "company_direct"
    other = "other"


class SourceStatus(str, enum.Enum):
    enabled = "enabled"
    disabled = "disabled"


class SourceHealth(str, enum.Enum):
    unknown = "unknown"
    healthy = "healthy"
    degraded = "degraded"
    failing = "failing"


class Source(Base, TimestampMixin):
    """Pluggable connector config (US-4.1 AC1). `config` holds
    connector-specific settings, e.g. a Greenhouse company board token.
    """

    __tablename__ = "sources"

    id: Mapped[uuid.UUID] = uuid_pk()
    name: Mapped[str] = mapped_column(String(255))
    type: Mapped[SourceType] = mapped_column(Enum(SourceType, name="source_type"))
    config: Mapped[dict] = mapped_column(JSONB, default=dict)
    schedule: Mapped[str | None] = mapped_column(String(100))

    status: Mapped[SourceStatus] = mapped_column(
        Enum(SourceStatus, name="source_status"), default=SourceStatus.enabled
    )
    health: Mapped[SourceHealth] = mapped_column(
        Enum(SourceHealth, name="source_health"), default=SourceHealth.unknown
    )
    consecutive_failures: Mapped[int] = mapped_column(default=0)
    last_run_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    last_error: Mapped[str | None] = mapped_column(String(1024))
