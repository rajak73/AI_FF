"""OTP re-verification endpoints (US-2.4).

When login/refresh is refused with 409 session_limit_exceeded /
device_limit_exceeded, the client sends the user here: an OTP to their own
phone, and on confirmation ALL refresh tokens are revoked and a fresh pair
is issued for the current device — clearing the gate.
"""

from fastapi import APIRouter, Depends, HTTPException, Request, status
from redis.asyncio import Redis
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import Settings, get_settings
from app.core.deps import client_ip, get_current_user, get_db, get_redis
from app.models.user import User
from app.schemas.auth import TokenPair
from app.schemas.reverify import ReverifyConfirmIn
from app.services import session_limits
from app.services.otp_service import OTPRateLimitError, OTPService

router = APIRouter(prefix="/auth/reverify", tags=["auth"])


@router.post("/request", status_code=status.HTTP_204_NO_CONTENT)
async def request_reverification(
    request: Request,
    user: User = Depends(get_current_user),
    redis: Redis = Depends(get_redis),
    settings: Settings = Depends(get_settings),
) -> None:
    if user.phone_number is None:
        raise HTTPException(
            status.HTTP_400_BAD_REQUEST, "No phone number on this account."
        )

    service = OTPService(redis, settings)
    try:
        await service.request_otp(user.phone_number, client_ip(request))
    except OTPRateLimitError as exc:
        raise HTTPException(status.HTTP_429_TOO_MANY_REQUESTS, exc.message) from exc


@router.post("/confirm", response_model=TokenPair)
async def confirm_reverification(
    body: ReverifyConfirmIn,
    request: Request,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
    redis: Redis = Depends(get_redis),
    settings: Settings = Depends(get_settings),
) -> TokenPair:
    if user.phone_number is None:
        raise HTTPException(
            status.HTTP_400_BAD_REQUEST, "No phone number on this account."
        )

    service = OTPService(redis, settings)
    ok = await service.verify_otp(user.phone_number, body.otp)
    if not ok:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "Invalid or expired OTP.")

    return await session_limits.reverify_and_reissue(
        db,
        settings,
        user,
        request.headers.get("user-agent"),
        client_ip(request),
        request.headers.get("x-device-id"),
    )
