import pytest

from app.services.otp_service import OTPRateLimitError, OTPService

PHONE = "+919876543210"
IP = "1.2.3.4"


async def test_request_otp_then_verify_succeeds(redis_client, settings):
    service = OTPService(redis_client, settings)
    otp = await service.request_otp(PHONE, IP)

    assert await service.verify_otp(PHONE, otp) is True


async def test_verify_otp_wrong_code_fails(redis_client, settings):
    service = OTPService(redis_client, settings)
    await service.request_otp(PHONE, IP)

    assert await service.verify_otp(PHONE, "000000") is False


async def test_verify_otp_is_single_use(redis_client, settings):
    service = OTPService(redis_client, settings)
    otp = await service.request_otp(PHONE, IP)

    assert await service.verify_otp(PHONE, otp) is True
    assert await service.verify_otp(PHONE, otp) is False


async def test_verify_otp_without_request_fails(redis_client, settings):
    service = OTPService(redis_client, settings)
    assert await service.verify_otp(PHONE, "123456") is False


async def test_otp_request_rate_limited_per_number(redis_client, settings):
    service = OTPService(redis_client, settings)
    for _ in range(settings.otp_max_per_number_per_hour):
        await service.request_otp(PHONE, f"9.9.9.{_}")  # vary IP to isolate the number limit

    with pytest.raises(OTPRateLimitError):
        await service.request_otp(PHONE, "9.9.9.99")


async def test_otp_request_rate_limited_per_ip(redis_client, settings):
    service = OTPService(redis_client, settings)
    for i in range(settings.otp_max_per_ip_per_minute):
        await service.request_otp(f"+9198765432{i:02d}", IP)

    with pytest.raises(OTPRateLimitError):
        await service.request_otp("+919876543299", IP)
