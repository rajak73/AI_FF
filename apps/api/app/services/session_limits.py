"""Session & device limits + forced re-verification (US-2.4).

Enforcement points (wired by the integrator into
`auth_service._issue_token_pair`):

- `check_limits` refuses a new token issue beyond the concurrent-session or
  rolling-30d-device caps — the user must re-verify via OTP instead of the
  oldest session being silently revoked (AC2).
- `record_anomaly_check` files an `abuse_cases` row (type=session_anomaly)
  when rotations come from >=2 distinct IPs inside a short window — signal
  only, no auto-block.
- `reverify_and_reissue` is the reset path used by the /auth/reverify
  endpoints: revokes ALL refresh tokens for the user and issues a fresh
  pair, clearing the gate.
"""

from __future__ import annotations

import uuid
from datetime import UTC, datetime, timedelta

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import Settings
from app.core.security import create_access_token, generate_refresh_token, hash_token
from app.models.abuse_case import AbuseCase, AbuseCaseStatus, AbuseCaseType
from app.models.audit_log import AuditLog
from app.models.refresh_token import RefreshToken
from app.models.user import User
from app.schemas.auth import TokenPair


class SessionLimitError(Exception):
    """Too many concurrent active sessions — resolve via OTP re-verification."""

    def __init__(self, message: str = "session_limit_exceeded"):
        self.message = message
        super().__init__(message)


class DeviceLimitError(Exception):
    """Too many distinct devices in the rolling 30d window — resolve via OTP
    re-verification."""

    def __init__(self, message: str = "device_limit_exceeded"):
        self.message = message
        super().__init__(message)


async def check_limits(
    db: AsyncSession,
    user_id: uuid.UUID,
    device_fingerprint: str | None,
    settings: Settings,
) -> None:
    """Raises when issuing one more refresh token for `user_id` would exceed
    the session or device caps. Called BEFORE the new token row is added.

    - SessionLimitError: active (non-revoked, non-expired) refresh tokens
      >= max_concurrent_sessions AND the new device_fingerprint is not one
      of the devices already holding an active session (a re-login from a
      known device at the cap is allowed — it replaces itself, not a slot).
    - DeviceLimitError: distinct device fingerprints issued tokens in the
      rolling 30 days, counting the new one, > max_devices_per_30d.
    """
    now = datetime.now(UTC)

    active_result = await db.execute(
        select(RefreshToken.device_fingerprint).where(
            RefreshToken.user_id == user_id,
            RefreshToken.revoked.is_(False),
            RefreshToken.expires_at > now,
        )
    )
    active_fingerprints = list(active_result.scalars().all())
    known_active = {fp for fp in active_fingerprints if fp is not None}

    if len(active_fingerprints) >= settings.max_concurrent_sessions and (
        device_fingerprint is None or device_fingerprint not in known_active
    ):
        raise SessionLimitError("session_limit_exceeded")

    window_start = now - timedelta(days=30)
    recent_result = await db.execute(
        select(RefreshToken.device_fingerprint)
        .where(
            RefreshToken.user_id == user_id,
            RefreshToken.created_at >= window_start,
            RefreshToken.device_fingerprint.is_not(None),
        )
        .distinct()
    )
    recent_devices = set(recent_result.scalars().all())
    if device_fingerprint is not None:
        recent_devices.add(device_fingerprint)

    if len(recent_devices) > settings.max_devices_per_30d:
        raise DeviceLimitError("device_limit_exceeded")


async def record_anomaly_check(
    db: AsyncSession,
    user_id: uuid.UUID,
    ip: str | None,
    settings: Settings,
) -> AbuseCase | None:
    """Files a session_anomaly abuse case when token issues/rotations for
    `user_id` came from >=2 distinct IPs within the configured window
    (including the current `ip`). Never blocks — review signal only.

    Deduped: if an OPEN session_anomaly case already exists for the user,
    no new case is created. Returns the created case (not committed) or None.
    """
    window_min = settings.session_anomaly_window_min
    window_start = datetime.now(UTC) - timedelta(minutes=window_min)

    ip_result = await db.execute(
        select(RefreshToken.ip_address)
        .where(
            RefreshToken.user_id == user_id,
            RefreshToken.created_at >= window_start,
            RefreshToken.ip_address.is_not(None),
        )
        .distinct()
    )
    ips = set(ip_result.scalars().all())
    if ip is not None:
        ips.add(ip)

    if len(ips) < 2:
        return None

    existing_result = await db.execute(
        select(AbuseCase.id).where(
            AbuseCase.user_id == user_id,
            AbuseCase.type == AbuseCaseType.session_anomaly,
            AbuseCase.status == AbuseCaseStatus.open,
        )
    )
    if existing_result.scalars().first() is not None:
        return None

    case = AbuseCase(
        user_id=user_id,
        type=AbuseCaseType.session_anomaly,
        status=AbuseCaseStatus.open,
        evidence={"ips": sorted(ips), "window_min": window_min},
    )
    db.add(case)
    return case


async def reverify_and_reissue(
    db: AsyncSession,
    settings: Settings,
    user: User,
    device_label: str | None,
    ip_address: str | None,
    device_fingerprint: str | None,
) -> TokenPair:
    """Successful OTP re-verification: revoke ALL refresh tokens for the
    user, then issue a fresh pair for the current device — this clears the
    session/device gate (limits are trivially satisfied afterwards).

    Token issuance mirrors auth_service._issue_token_pair (kept inline here
    so the shared auth service is not modified by this feature).
    """
    now = datetime.now(UTC)

    tokens_result = await db.execute(
        select(RefreshToken).where(
            RefreshToken.user_id == user.id, RefreshToken.revoked.is_(False)
        )
    )
    for stored in tokens_result.scalars().all():
        stored.revoked = True

    access_token = create_access_token(str(user.id))
    refresh_token = generate_refresh_token()
    expires_at = now + timedelta(days=settings.refresh_token_ttl_days)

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
    db.add(
        AuditLog(
            actor_id=user.id,
            action="user.reverify",
            target_type="user",
            target_id=str(user.id),
        )
    )
    await db.commit()
    return TokenPair(access_token=access_token, refresh_token=refresh_token)
