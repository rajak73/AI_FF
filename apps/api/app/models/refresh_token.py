from __future__ import annotations

import uuid
from datetime import datetime

from sqlalchemy import Boolean, DateTime, ForeignKey, String
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base, TimestampMixin, uuid_pk


class RefreshToken(Base, TimestampMixin):
    """Refresh tokens are stored hashed and revocable server-side (US-1.4) —
    logout and rotation invalidate the row rather than relying on the client
    to discard the token.
    """

    __tablename__ = "refresh_tokens"

    id: Mapped[uuid.UUID] = uuid_pk()
    user_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("users.id", ondelete="CASCADE"), index=True
    )

    token_hash: Mapped[str] = mapped_column(String(64), unique=True, index=True)
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    revoked: Mapped[bool] = mapped_column(Boolean, default=False)

    device_label: Mapped[str | None] = mapped_column(String(255))
    ip_address: Mapped[str | None] = mapped_column(String(64))

    # P3 (US-2.4): session/device limits — client-provided X-Device-Id (or UA
    # hash fallback), plus rotation tracking for anomaly detection.
    device_fingerprint: Mapped[str | None] = mapped_column(String(64), index=True)
    last_used_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
