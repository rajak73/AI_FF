import uuid

import pytest

from app.services.verification import service as verification_service

EMAIL = "student@iitb.ac.in"


async def test_institution_code_is_burned_after_max_wrong_attempts(redis_client, settings):
    user_id = uuid.uuid4()
    await redis_client.set(
        verification_service._institution_code_key(user_id, EMAIL),
        verification_service._hash_code("123456"),
        ex=settings.otp_ttl_seconds,
    )

    for _ in range(settings.otp_max_verify_attempts):
        with pytest.raises(verification_service.InvalidCodeError):
            # db is never touched on the failure path
            await verification_service.confirm_institution_email(
                None, redis_client, user_id, EMAIL, "000000", settings  # type: ignore[arg-type]
            )

    # Even the right code is refused once the attempt budget is spent.
    with pytest.raises(verification_service.InvalidCodeError):
        await verification_service.confirm_institution_email(
            None, redis_client, user_id, EMAIL, "123456", settings  # type: ignore[arg-type]
        )
