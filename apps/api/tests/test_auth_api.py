import pytest
from httpx import ASGITransport, AsyncClient

from app.core.deps import get_db, get_redis, get_settings
from app.main import app

PHONE = "+919876543210"


@pytest.fixture
async def client(db_session, redis_client, settings):
    app.dependency_overrides[get_db] = lambda: db_session
    app.dependency_overrides[get_redis] = lambda: redis_client
    app.dependency_overrides[get_settings] = lambda: settings

    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://test") as ac:
        yield ac

    app.dependency_overrides.clear()


async def test_full_signup_and_login_flow(client, redis_client, settings):
    resp = await client.post("/api/v1/auth/otp/request", json={"phone_number": PHONE})
    assert resp.status_code == 204

    # The API only stores a hash of the OTP (never the raw code) — go through
    # the service directly here to obtain a real code to verify against,
    # the same way a dev reading the logged OTP would in OTP_DEV_LOG_ONLY mode.
    from app.services.otp_service import OTPService

    service = OTPService(redis_client, settings)
    fresh_otp = await service.request_otp(PHONE, "9.9.9.9")

    resp = await client.post(
        "/api/v1/auth/otp/verify", json={"phone_number": PHONE, "otp": fresh_otp}
    )
    assert resp.status_code == 200
    tokens = resp.json()
    assert "access_token" in tokens
    assert "refresh_token" in tokens

    resp = await client.get(
        "/api/v1/auth/me", headers={"Authorization": f"Bearer {tokens['access_token']}"}
    )
    assert resp.status_code == 200
    assert resp.json()["phone_number"] == PHONE
    assert resp.json()["is_admin"] is False

    resp = await client.post("/api/v1/auth/refresh", json={"refresh_token": tokens["refresh_token"]})
    assert resp.status_code == 200
    new_tokens = resp.json()
    assert new_tokens["refresh_token"] != tokens["refresh_token"]

    resp = await client.post("/api/v1/auth/logout", json={"refresh_token": new_tokens["refresh_token"]})
    assert resp.status_code == 204

    resp = await client.post(
        "/api/v1/auth/refresh", json={"refresh_token": new_tokens["refresh_token"]}
    )
    assert resp.status_code == 401


async def test_me_without_token_is_unauthorized(client):
    resp = await client.get("/api/v1/auth/me")
    assert resp.status_code == 401


async def test_otp_request_rate_limit_returns_429(client, settings):
    for i in range(settings.otp_max_per_ip_per_minute):
        resp = await client.post(
            "/api/v1/auth/otp/request", json={"phone_number": f"+9198765432{i:02d}"}
        )
        assert resp.status_code == 204

    resp = await client.post("/api/v1/auth/otp/request", json={"phone_number": "+919876543299"})
    assert resp.status_code == 429
