from datetime import UTC, datetime, timedelta

import pytest
from sqlalchemy import select

from app.core.security import decode_access_token, generate_refresh_token, hash_token
from app.models.abuse_case import AbuseCase, AbuseCaseStatus, AbuseCaseType
from app.models.refresh_token import RefreshToken
from app.models.user import AuthProvider, User
from app.services import session_limits
from app.services.otp_service import OTPService

PHONE = "+919876543210"


async def _make_user(db) -> User:
    user = User(phone_number=PHONE, phone_verified=True, auth_provider=AuthProvider.phone)
    db.add(user)
    await db.flush()
    return user


def _token(
    user_id,
    fingerprint: str | None,
    ip: str = "1.1.1.1",
    revoked: bool = False,
) -> RefreshToken:
    return RefreshToken(
        user_id=user_id,
        token_hash=hash_token(generate_refresh_token()),
        expires_at=datetime.now(UTC) + timedelta(days=30),
        device_fingerprint=fingerprint,
        ip_address=ip,
        revoked=revoked,
    )


# --- check_limits: concurrent sessions -------------------------------------


async def test_third_concurrent_session_raises_session_limit(db_session, settings):
    user = await _make_user(db_session)
    db_session.add(_token(user.id, "device-1"))
    db_session.add(_token(user.id, "device-2"))
    await db_session.flush()

    with pytest.raises(session_limits.SessionLimitError) as exc_info:
        await session_limits.check_limits(db_session, user.id, "device-3", settings)
    assert exc_info.value.message == "session_limit_exceeded"


async def test_same_device_relogin_allowed_at_session_cap(db_session, settings):
    user = await _make_user(db_session)
    db_session.add(_token(user.id, "device-1"))
    db_session.add(_token(user.id, "device-2"))
    await db_session.flush()

    # A known device re-logging in at the cap replaces itself, not a slot.
    await session_limits.check_limits(db_session, user.id, "device-1", settings)


async def test_revoked_and_expired_tokens_do_not_count_as_active(db_session, settings):
    user = await _make_user(db_session)
    db_session.add(_token(user.id, "device-1", revoked=True))
    expired = _token(user.id, "device-2")
    expired.expires_at = datetime.now(UTC) - timedelta(days=1)
    db_session.add(expired)
    await db_session.flush()

    await session_limits.check_limits(db_session, user.id, "device-3", settings)


# --- check_limits: rolling-30d device cap ----------------------------------


async def test_fourth_device_in_30d_raises_device_limit(db_session, settings):
    user = await _make_user(db_session)
    # Revoked so the concurrent-session check passes; issuance still counts
    # toward the rolling-30d distinct-device window.
    db_session.add(_token(user.id, "device-1", revoked=True))
    db_session.add(_token(user.id, "device-2", revoked=True))
    db_session.add(_token(user.id, "device-3", revoked=True))
    await db_session.flush()

    with pytest.raises(session_limits.DeviceLimitError) as exc_info:
        await session_limits.check_limits(db_session, user.id, "device-4", settings)
    assert exc_info.value.message == "device_limit_exceeded"


async def test_known_device_does_not_trip_device_limit(db_session, settings):
    user = await _make_user(db_session)
    db_session.add(_token(user.id, "device-1", revoked=True))
    db_session.add(_token(user.id, "device-2", revoked=True))
    db_session.add(_token(user.id, "device-3", revoked=True))
    await db_session.flush()

    await session_limits.check_limits(db_session, user.id, "device-2", settings)


# --- record_anomaly_check ---------------------------------------------------


async def test_anomaly_case_created_for_two_ips_in_window(db_session, settings):
    user = await _make_user(db_session)
    db_session.add(_token(user.id, "device-1", ip="1.1.1.1"))
    await db_session.flush()

    case = await session_limits.record_anomaly_check(
        db_session, user.id, "2.2.2.2", settings
    )
    await db_session.commit()

    assert case is not None
    assert case.type == AbuseCaseType.session_anomaly
    assert case.status == AbuseCaseStatus.open
    assert sorted(case.evidence["ips"]) == ["1.1.1.1", "2.2.2.2"]
    assert case.evidence["window_min"] == settings.session_anomaly_window_min


async def test_anomaly_case_not_duplicated_while_open(db_session, settings):
    user = await _make_user(db_session)
    db_session.add(_token(user.id, "device-1", ip="1.1.1.1"))
    db_session.add(_token(user.id, "device-2", ip="2.2.2.2"))
    await db_session.flush()

    first = await session_limits.record_anomaly_check(
        db_session, user.id, "2.2.2.2", settings
    )
    await db_session.commit()
    second = await session_limits.record_anomaly_check(
        db_session, user.id, "3.3.3.3", settings
    )
    await db_session.commit()

    assert first is not None
    assert second is None
    result = await db_session.execute(
        select(AbuseCase).where(
            AbuseCase.user_id == user.id,
            AbuseCase.type == AbuseCaseType.session_anomaly,
        )
    )
    assert len(result.scalars().all()) == 1


async def test_no_anomaly_case_for_single_ip(db_session, settings):
    user = await _make_user(db_session)
    db_session.add(_token(user.id, "device-1", ip="1.1.1.1"))
    await db_session.flush()

    case = await session_limits.record_anomaly_check(
        db_session, user.id, "1.1.1.1", settings
    )
    assert case is None


# --- reverify_and_reissue ---------------------------------------------------


async def test_reverify_revokes_all_tokens_and_issues_fresh_pair(db_session, settings):
    user = await _make_user(db_session)
    db_session.add(_token(user.id, "device-1"))
    db_session.add(_token(user.id, "device-2"))
    await db_session.flush()

    tokens = await session_limits.reverify_and_reissue(
        db_session, settings, user, "pytest-agent", "9.9.9.9", "device-new"
    )

    assert decode_access_token(tokens.access_token) == str(user.id)

    result = await db_session.execute(
        select(RefreshToken).where(RefreshToken.user_id == user.id)
    )
    rows = result.scalars().all()
    assert len(rows) == 3
    active = [r for r in rows if not r.revoked]
    assert len(active) == 1
    assert active[0].token_hash == hash_token(tokens.refresh_token)
    assert active[0].device_fingerprint == "device-new"

    # The gate is cleared: the fresh device passes the limit checks.
    await session_limits.check_limits(db_session, user.id, "device-new", settings)


async def test_reverify_otp_roundtrip_with_fakeredis(db_session, settings, redis_client):
    """Mirror of the /auth/reverify router flow: OTP requested to the user's
    own phone (fakeredis), verified, then all sessions are reset."""
    user = await _make_user(db_session)
    db_session.add(_token(user.id, "device-1"))
    db_session.add(_token(user.id, "device-2"))
    await db_session.flush()

    service = OTPService(redis_client, settings)
    otp = await service.request_otp(user.phone_number, "9.9.9.9")
    assert await service.verify_otp(user.phone_number, otp) is True

    tokens = await session_limits.reverify_and_reissue(
        db_session, settings, user, "pytest-agent", "9.9.9.9", "device-new"
    )

    result = await db_session.execute(
        select(RefreshToken).where(
            RefreshToken.user_id == user.id, RefreshToken.revoked.is_(False)
        )
    )
    active = result.scalars().all()
    assert len(active) == 1
    assert active[0].token_hash == hash_token(tokens.refresh_token)
