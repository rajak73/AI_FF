import logging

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


async def test_verify_otp_locks_out_after_max_wrong_attempts(redis_client, settings):
    service = OTPService(redis_client, settings)
    otp = await service.request_otp(PHONE, IP)
    wrong = "000000" if otp != "000000" else "111111"

    for _ in range(settings.otp_max_verify_attempts):
        assert await service.verify_otp(PHONE, wrong) is False

    # The correct code no longer works once the attempt budget is spent.
    assert await service.verify_otp(PHONE, otp) is False


async def test_verify_otp_correct_code_within_attempt_budget(redis_client, settings):
    service = OTPService(redis_client, settings)
    otp = await service.request_otp(PHONE, IP)
    wrong = "000000" if otp != "000000" else "111111"

    for _ in range(settings.otp_max_verify_attempts - 1):
        assert await service.verify_otp(PHONE, wrong) is False

    assert await service.verify_otp(PHONE, otp) is True


async def test_new_otp_resets_attempt_budget(redis_client, settings):
    service = OTPService(redis_client, settings)
    await service.request_otp(PHONE, IP)
    for _ in range(settings.otp_max_verify_attempts):
        await service.verify_otp(PHONE, "999999x")

    otp = await service.request_otp(PHONE, "5.6.7.8")
    assert await service.verify_otp(PHONE, otp) is True


async def test_rate_limit_counters_always_have_a_ttl(redis_client, settings):
    service = OTPService(redis_client, settings)
    await service.request_otp(PHONE, IP)

    assert 0 < await redis_client.ttl(f"otp:rate:number:{PHONE}") <= 3600
    assert 0 < await redis_client.ttl(f"otp:rate:ip:{IP}") <= 60


async def test_throttled_ip_does_not_burn_the_numbers_quota(redis_client, settings):
    service = OTPService(redis_client, settings)
    for i in range(settings.otp_max_per_ip_per_minute):
        await service.request_otp(f"+9198765432{i:02d}", IP)

    for _ in range(10):
        with pytest.raises(OTPRateLimitError):
            await service.request_otp(PHONE, IP)

    # The victim number can still get a code from a different network.
    await service.request_otp(PHONE, "8.8.4.4")


async def test_otp_is_not_logged_outside_development(redis_client, settings, caplog):
    prod_like = settings.model_copy(update={"env": "staging"})
    service = OTPService(redis_client, prod_like)
    with caplog.at_level(logging.INFO, logger="otp"):
        otp = await service.request_otp(PHONE, IP)
    assert otp not in caplog.text


async def test_otp_is_logged_in_development(redis_client, settings, caplog):
    service = OTPService(redis_client, settings)
    with caplog.at_level(logging.INFO, logger="otp"):
        otp = await service.request_otp(PHONE, IP)
    assert otp in caplog.text
