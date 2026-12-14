import asyncio
from datetime import UTC, datetime, timedelta

import pytest
from sqlalchemy import select
from sqlalchemy.ext.asyncio import async_sessionmaker

from app.core.security import decode_access_token, generate_refresh_token, hash_token
from app.models.audit_log import AuditLog
from app.models.refresh_token import RefreshToken
from app.models.user import User
from app.services import auth_service, session_limits

PHONE = "+919876543210"


def _foreign_token(user_id, fingerprint: str) -> RefreshToken:
    """An active refresh token for `user_id`/`fingerprint` created outside
    of auth_service, for pre-seeding session/device-cap scenarios."""
    return RefreshToken(
        user_id=user_id,
        token_hash=hash_token(generate_refresh_token()),
        expires_at=datetime.now(UTC) + timedelta(days=30),
        device_fingerprint=fingerprint,
    )


async def test_signup_creates_user_and_profile(db_session, settings):
    tokens, created = await auth_service.signup_or_login_with_phone(
        db_session, settings, PHONE, None, "pytest-agent", "1.2.3.4"
    )

    assert created is True
    assert decode_access_token(tokens.access_token) is not None

    result = await db_session.execute(select(User).where(User.phone_number == PHONE))
    user = result.scalar_one()
    assert user.phone_verified is True


async def test_repeat_signup_with_same_number_logs_in_instead(db_session, settings):
    _tokens1, created1 = await auth_service.signup_or_login_with_phone(
        db_session, settings, PHONE, None, "agent", "1.2.3.4"
    )
    _tokens2, created2 = await auth_service.signup_or_login_with_phone(
        db_session, settings, PHONE, None, "agent", "1.2.3.4"
    )

    assert created1 is True
    assert created2 is False  # US-1.1 AC3: no duplicate account for an active number

    result = await db_session.execute(select(User).where(User.phone_number == PHONE))
    assert len(result.scalars().all()) == 1


async def test_refresh_rotates_token_and_invalidates_old_one(db_session, settings):
    tokens, _created = await auth_service.signup_or_login_with_phone(
        db_session, settings, PHONE, None, "agent", "1.2.3.4"
    )

    new_tokens = await auth_service.refresh_tokens(
        db_session, settings, tokens.refresh_token, "agent", "1.2.3.4"
    )
    assert new_tokens.refresh_token != tokens.refresh_token

    with pytest.raises(auth_service.AuthError):
        await auth_service.refresh_tokens(db_session, settings, tokens.refresh_token, "agent", "1.2.3.4")


async def test_concurrent_refresh_with_same_token_succeeds_only_once(
    db_engine, db_session, settings
):
    """Two refreshes racing with the same token must not both rotate it: the
    row is locked (SELECT ... FOR UPDATE), so the second sees it revoked."""
    tokens, _created = await auth_service.signup_or_login_with_phone(
        db_session, settings, PHONE, None, "agent", "1.2.3.4"
    )

    factory = async_sessionmaker(db_engine, expire_on_commit=False)

    async def refresh_in_own_session():
        async with factory() as session:
            return await auth_service.refresh_tokens(
                session, settings, tokens.refresh_token, "agent", "1.2.3.4"
            )

    results = await asyncio.gather(
        refresh_in_own_session(), refresh_in_own_session(), return_exceptions=True
    )

    successes = [r for r in results if not isinstance(r, BaseException)]
    failures = [r for r in results if isinstance(r, auth_service.AuthError)]
    assert len(successes) == 1, results
    assert len(failures) == 1, results


async def test_logout_revokes_refresh_token(db_session, settings):
    tokens, _created = await auth_service.signup_or_login_with_phone(
        db_session, settings, PHONE, None, "agent", "1.2.3.4"
    )

    await auth_service.logout(db_session, tokens.refresh_token)

    with pytest.raises(auth_service.AuthError):
        await auth_service.refresh_tokens(db_session, settings, tokens.refresh_token, "agent", "1.2.3.4")


async def test_google_login_creates_user_by_email(db_session, settings):
    tokens, created = await auth_service.login_with_google(
        db_session, settings, "student@example.com", "google-sub-1", "agent", "1.2.3.4"
    )
    assert created is True
    assert decode_access_token(tokens.access_token) is not None


async def test_google_login_links_existing_email_instead_of_duplicating(db_session, settings):
    _tokens1, created1 = await auth_service.login_with_google(
        db_session, settings, "student@example.com", "google-sub-1", "agent", "1.2.3.4"
    )
    _tokens2, created2 = await auth_service.login_with_google(
        db_session, settings, "student@example.com", "google-sub-1", "agent", "1.2.3.4"
    )

    assert created1 is True
    assert created2 is False  # US-1.2 AC2: link by verified email, not duplicate

    result = await db_session.execute(select(User).where(User.email == "student@example.com"))
    assert len(result.scalars().all()) == 1


# --- session-limit / re-verification bug fixes (US-2.4) --------------------


async def test_same_device_relogin_does_not_stack_active_sessions(db_session, settings):
    """Bug 1: relogging in from the same device_fingerprint must replace
    that device's session, not add a second row alongside it."""
    tokens1, _ = await auth_service.signup_or_login_with_phone(
        db_session, settings, PHONE, None, "agent", "1.2.3.4", "device-1"
    )
    tokens2, _ = await auth_service.signup_or_login_with_phone(
        db_session, settings, PHONE, None, "agent", "1.2.3.4", "device-1"
    )
    assert tokens2.refresh_token != tokens1.refresh_token

    result = await db_session.execute(select(User).where(User.phone_number == PHONE))
    user = result.scalar_one()

    rows_result = await db_session.execute(
        select(RefreshToken).where(RefreshToken.user_id == user.id)
    )
    rows = rows_result.scalars().all()
    active = [r for r in rows if not r.revoked]

    assert len(active) == 1
    assert active[0].token_hash == hash_token(tokens2.refresh_token)
    # The old session is gone, not merely uncounted.
    revoked = [r for r in rows if r.revoked]
    assert len(revoked) == 1
    assert revoked[0].token_hash == hash_token(tokens1.refresh_token)


async def test_third_device_otp_login_auto_reverifies_instead_of_409(db_session, settings):
    """Bug 2: tripping the session cap on an OTP login must not 409 with no
    token to reach /auth/reverify — the OTP just verified auto-clears the
    gate and the login succeeds."""
    await auth_service.signup_or_login_with_phone(
        db_session, settings, PHONE, None, "agent", "1.2.3.4", "device-1"
    )
    await auth_service.signup_or_login_with_phone(
        db_session, settings, PHONE, None, "agent", "1.2.3.4", "device-2"
    )

    # device-1 and device-2 are both active, sitting at max_concurrent_sessions
    # (default 2) — a new device would normally raise SessionLimitError.
    tokens3, created3 = await auth_service.signup_or_login_with_phone(
        db_session, settings, PHONE, None, "agent", "1.2.3.4", "device-3"
    )
    assert created3 is False
    assert decode_access_token(tokens3.access_token) is not None

    result = await db_session.execute(select(User).where(User.phone_number == PHONE))
    user = result.scalar_one()

    rows_result = await db_session.execute(
        select(RefreshToken).where(RefreshToken.user_id == user.id)
    )
    rows = rows_result.scalars().all()
    active = [r for r in rows if not r.revoked]

    assert len(active) == 1
    assert active[0].device_fingerprint == "device-3"
    assert active[0].token_hash == hash_token(tokens3.refresh_token)

    audit_result = await db_session.execute(
        select(AuditLog).where(
            AuditLog.actor_id == user.id,
            AuditLog.action == "user.session_limit_auto_reverify",
        )
    )
    assert audit_result.scalars().first() is not None


async def test_device_cap_breach_on_otp_login_also_auto_reverifies(db_session, settings):
    """Bug 2 also covers DeviceLimitError (rolling-30d distinct-device cap),
    not just SessionLimitError — both are raised from the same check_limits
    call and must both be resolved by the just-verified OTP."""
    await auth_service.signup_or_login_with_phone(
        db_session, settings, PHONE, None, "agent", "1.1.1.1", "device-1"
    )
    result = await db_session.execute(select(User).where(User.phone_number == PHONE))
    user = result.scalar_one()

    # Revoke device-1's session and seed two more historical (revoked)
    # devices inside the 30d window, so the concurrent-session cap is not
    # at risk (0 active) but the distinct-device cap (default 3) is.
    active_result = await db_session.execute(
        select(RefreshToken).where(RefreshToken.user_id == user.id)
    )
    for row in active_result.scalars().all():
        row.revoked = True
    device2 = _foreign_token(user.id, "device-2")
    device2.revoked = True
    device3 = _foreign_token(user.id, "device-3")
    device3.revoked = True
    db_session.add(device2)
    db_session.add(device3)
    await db_session.flush()

    tokens, _created = await auth_service.signup_or_login_with_phone(
        db_session, settings, PHONE, None, "agent", "1.1.1.1", "device-4"
    )
    assert decode_access_token(tokens.access_token) is not None

    rows_result = await db_session.execute(
        select(RefreshToken).where(RefreshToken.user_id == user.id)
    )
    active = [r for r in rows_result.scalars().all() if not r.revoked]
    assert len(active) == 1
    assert active[0].device_fingerprint == "device-4"


async def test_google_login_still_409s_on_session_limit(db_session, settings):
    """Google login deliberately keeps the hard block: a Google round-trip
    is not fresh proof of identity the way a just-entered OTP is."""
    await auth_service.login_with_google(
        db_session, settings, "student@example.com", "google-sub-1", "agent", "1.2.3.4", "device-1"
    )
    await auth_service.login_with_google(
        db_session, settings, "student@example.com", "google-sub-1", "agent", "1.2.3.4", "device-2"
    )

    with pytest.raises(session_limits.SessionLimitError):
        await auth_service.login_with_google(
            db_session,
            settings,
            "student@example.com",
            "google-sub-1",
            "agent",
            "1.2.3.4",
            "device-3",
        )


async def test_refresh_still_409s_on_session_limit(db_session, settings):
    """Silent token rotation deliberately keeps the hard block: it carries
    no fresh proof of identity, unlike a just-entered OTP."""
    tokens, _ = await auth_service.signup_or_login_with_phone(
        db_session, settings, PHONE, None, "agent", "1.2.3.4", "device-1"
    )
    result = await db_session.execute(select(User).where(User.phone_number == PHONE))
    user = result.scalar_one()

    # Two other devices are active independent of the one about to be
    # rotated, so the cap is still breached even after rotation revokes the
    # old device-1 row.
    db_session.add(_foreign_token(user.id, "device-2"))
    db_session.add(_foreign_token(user.id, "device-3"))
    await db_session.flush()

    with pytest.raises(session_limits.SessionLimitError):
        await auth_service.refresh_tokens(
            db_session, settings, tokens.refresh_token, "agent", "1.2.3.4", "device-4"
        )
