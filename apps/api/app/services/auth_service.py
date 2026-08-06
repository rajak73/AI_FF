from __future__ import annotations

import uuid
from datetime import UTC, datetime, timedelta

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import Settings
from app.core.security import (
    create_access_token,
    generate_refresh_token,
    hash_password,
    hash_token,
    verify_password,
)
from app.models.audit_log import AuditLog
from app.models.profile import Profile
from app.models.refresh_token import RefreshToken
from app.models.user import AuthProvider, User, UserStatus
from app.schemas.auth import TokenPair
from app.services.session_limits import check_limits, record_anomaly_check


class AuthError(Exception):
    def __init__(self, message: str):
        self.message = message


async def _write_audit_log(
    db: AsyncSession, actor_id: uuid.UUID | None, action: str, target_id: str | None = None
) -> None:
    db.add(AuditLog(actor_id=actor_id, action=action, target_type="user", target_id=target_id))


async def _issue_token_pair(
    db: AsyncSession,
    settings: Settings,
    user: User,
    device_label: str | None,
    ip_address: str | None,
    device_fingerprint: str | None = None,
) -> TokenPair:
    # US-2.4: refuse issuance beyond the session/device caps (raises before
    # any token row is added) and file a session-anomaly abuse case when
    # recent issues span multiple IPs — both live in session_limits.
    await check_limits(db, user.id, device_fingerprint, settings)
    await record_anomaly_check(db, user.id, ip_address, settings)

    access_token = create_access_token(str(user.id))
    refresh_token = generate_refresh_token()
    expires_at = datetime.now(UTC) + timedelta(days=settings.refresh_token_ttl_days)

    db.add(
        RefreshToken(
            user_id=user.id,
            token_hash=hash_token(refresh_token),
            expires_at=expires_at,
            device_label=device_label,
            ip_address=ip_address,
            device_fingerprint=device_fingerprint,
        )
    )
    return TokenPair(access_token=access_token, refresh_token=refresh_token)


async def get_or_create_user_by_phone(
    db: AsyncSession, phone_number: str, password: str | None
) -> tuple[User, bool]:
    """Returns (user, created). Enforces US-1.1 AC3: an existing active
    account for this number routes to login rather than creating a duplicate.
    """
    result = await db.execute(
        select(User).where(User.phone_number == phone_number, User.status == UserStatus.active)
    )
    user = result.scalar_one_or_none()
    created = False

    if user is None:
        user = User(
            phone_number=phone_number,
            phone_verified=True,
            auth_provider=AuthProvider.phone,
            password_hash=hash_password(password) if password else None,
        )
        db.add(user)
        await db.flush()
        db.add(Profile(user_id=user.id))
        created = True

    return user, created


async def signup_or_login_with_phone(
    db: AsyncSession,
    settings: Settings,
    phone_number: str,
    password: str | None,
    device_label: str | None,
    ip_address: str | None,
    device_fingerprint: str | None = None,
) -> tuple[TokenPair, bool]:
    user, created = await get_or_create_user_by_phone(db, phone_number, password)
    await _write_audit_log(
        db, user.id, "user.signup" if created else "user.login_otp", str(user.id)
    )
    tokens = await _issue_token_pair(
        db, settings, user, device_label, ip_address, device_fingerprint
    )
    await db.commit()
    return tokens, created


async def login_with_password(
    db: AsyncSession,
    settings: Settings,
    phone_number: str,
    password: str,
    device_label: str | None,
    ip_address: str | None,
    device_fingerprint: str | None = None,
) -> TokenPair:
    result = await db.execute(
        select(User).where(User.phone_number == phone_number, User.status == UserStatus.active)
    )
    user = result.scalar_one_or_none()
    if user is None or user.password_hash is None or not verify_password(password, user.password_hash):
        raise AuthError("Invalid phone number or password.")

    await _write_audit_log(db, user.id, "user.login_password", str(user.id))
    tokens = await _issue_token_pair(
        db, settings, user, device_label, ip_address, device_fingerprint
    )
    await db.commit()
    return tokens


async def get_or_link_user_by_google(
    db: AsyncSession, email: str, google_sub: str
) -> tuple[User, bool]:
    """US-1.2 AC2: if the Google email matches an existing account's email,
    link rather than create a duplicate.
    """
    result = await db.execute(
        select(User).where(User.email == email, User.status == UserStatus.active)
    )
    user = result.scalar_one_or_none()
    created = False

    if user is None:
        user = User(
            email=email,
            email_verified=True,
            auth_provider=AuthProvider.google,
        )
        db.add(user)
        await db.flush()
        db.add(Profile(user_id=user.id))
        created = True
    elif not user.email_verified:
        user.email_verified = True

    return user, created


async def login_with_google(
    db: AsyncSession,
    settings: Settings,
    email: str,
    google_sub: str,
    device_label: str | None,
    ip_address: str | None,
    device_fingerprint: str | None = None,
) -> tuple[TokenPair, bool]:
    user, created = await get_or_link_user_by_google(db, email, google_sub)
    await _write_audit_log(
        db, user.id, "user.signup_google" if created else "user.login_google", str(user.id)
    )
    tokens = await _issue_token_pair(
        db, settings, user, device_label, ip_address, device_fingerprint
    )
    await db.commit()
    return tokens, created


async def refresh_tokens(
    db: AsyncSession,
    settings: Settings,
    refresh_token: str,
    device_label: str | None,
    ip_address: str | None,
    device_fingerprint: str | None = None,
) -> TokenPair:
    """Rotates the refresh token on every use (US-1.4): the old row is
    revoked and a new one issued, so a stolen-and-reused token is detectable.
    """
    token_hash = hash_token(refresh_token)
    token_result = await db.execute(
        select(RefreshToken).where(RefreshToken.token_hash == token_hash)
    )
    stored = token_result.scalar_one_or_none()

    if stored is None or stored.revoked or stored.expires_at < datetime.now(UTC):
        raise AuthError("Invalid or expired refresh token.")

    stored.revoked = True
    stored.last_used_at = datetime.now(UTC)

    user_result = await db.execute(select(User).where(User.id == stored.user_id))
    user = user_result.scalar_one_or_none()
    if user is None or user.status != UserStatus.active:
        raise AuthError("Account is not active.")

    await _write_audit_log(db, user.id, "user.token_refresh", str(user.id))
    tokens = await _issue_token_pair(
        db, settings, user, device_label, ip_address, device_fingerprint
    )
    await db.commit()
    return tokens


async def logout(db: AsyncSession, refresh_token: str) -> None:
    token_hash = hash_token(refresh_token)
    result = await db.execute(select(RefreshToken).where(RefreshToken.token_hash == token_hash))
    stored = result.scalar_one_or_none()
    if stored is not None:
        stored.revoked = True
        await _write_audit_log(db, stored.user_id, "user.logout", str(stored.user_id))
        await db.commit()
