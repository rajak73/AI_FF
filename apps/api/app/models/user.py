from __future__ import annotations

import enum
import uuid
from datetime import datetime

from sqlalchemy import Boolean, DateTime, Enum, Index, String, text
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base, TimestampMixin, uuid_pk


class AuthProvider(str, enum.Enum):
    phone = "phone"
    google = "google"


class UserStatus(str, enum.Enum):
    active = "active"
    inactive = "inactive"
    blocked = "blocked"


class User(Base, TimestampMixin):
    __tablename__ = "users"

    __table_args__ = (
        # Partial unique indexes: uniqueness applies only to active accounts (US-2.1
        # AC1/AC2), so a blocked/inactive account's number or email can be reclaimed.
        Index(
            "ix_users_phone_number_active_unique",
            "phone_number",
            unique=True,
            postgresql_where=text("status = 'active'"),
        ),
        Index(
            "ix_users_email_active_unique",
            "email",
            unique=True,
            postgresql_where=text("status = 'active'"),
        ),
    )

    id: Mapped[uuid.UUID] = uuid_pk()

    # Nullable because a user may sign up via Google-only or phone-only initially.
    phone_number: Mapped[str | None] = mapped_column(String(20), index=True)
    email: Mapped[str | None] = mapped_column(String(320), index=True)

    password_hash: Mapped[str | None] = mapped_column(String(255))
    auth_provider: Mapped[AuthProvider] = mapped_column(
        Enum(AuthProvider, name="auth_provider"), default=AuthProvider.phone
    )
    status: Mapped[UserStatus] = mapped_column(
        Enum(UserStatus, name="user_status"), default=UserStatus.active
    )

    phone_verified: Mapped[bool] = mapped_column(Boolean, default=False)
    email_verified: Mapped[bool] = mapped_column(Boolean, default=False)

    is_admin: Mapped[bool] = mapped_column(Boolean, default=False)

    # Drives the feed's "new since your last visit" marker (US-6.1) —
    # updated on each /feed request, not on every API call.
    last_active_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
