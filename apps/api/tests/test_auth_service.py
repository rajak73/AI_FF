import pytest
from sqlalchemy import select

from app.core.security import decode_access_token
from app.models.user import User
from app.services import auth_service

PHONE = "+919876543210"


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
