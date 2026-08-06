from fastapi import APIRouter, Depends, HTTPException, Request, status
from redis.asyncio import Redis
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import Settings, get_settings
from app.core.deps import client_ip, get_current_user, get_db, get_redis
from app.models.user import User
from app.schemas.auth import (
    GoogleAuthIn,
    OTPRequestIn,
    OTPVerifyIn,
    RefreshIn,
    TokenPair,
    UserOut,
)
from app.services import auth_service
from app.services.oauth_service import GoogleTokenError, verify_google_id_token
from app.services.otp_service import OTPRateLimitError, OTPService
from app.services.session_limits import DeviceLimitError, SessionLimitError

router = APIRouter(prefix="/auth", tags=["auth"])


@router.post("/otp/request", status_code=status.HTTP_204_NO_CONTENT)
async def request_otp(
    body: OTPRequestIn,
    request: Request,
    redis: Redis = Depends(get_redis),
    settings: Settings = Depends(get_settings),
) -> None:
    service = OTPService(redis, settings)
    try:
        await service.request_otp(body.phone_number, client_ip(request))
    except OTPRateLimitError as exc:
        raise HTTPException(status.HTTP_429_TOO_MANY_REQUESTS, exc.message) from exc


@router.post("/otp/verify", response_model=TokenPair)
async def verify_otp(
    body: OTPVerifyIn,
    request: Request,
    db: AsyncSession = Depends(get_db),
    redis: Redis = Depends(get_redis),
    settings: Settings = Depends(get_settings),
) -> TokenPair:
    service = OTPService(redis, settings)
    ok = await service.verify_otp(body.phone_number, body.otp)
    if not ok:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "Invalid or expired OTP.")

    try:
        tokens, _created = await auth_service.signup_or_login_with_phone(
            db,
            settings,
            body.phone_number,
            body.password,
            request.headers.get("user-agent"),
            client_ip(request),
            request.headers.get("x-device-id"),
        )
    except (SessionLimitError, DeviceLimitError) as exc:
        raise HTTPException(status.HTTP_409_CONFLICT, exc.message) from exc
    return tokens


@router.post("/google", response_model=TokenPair)
async def google_auth(
    body: GoogleAuthIn,
    request: Request,
    db: AsyncSession = Depends(get_db),
    settings: Settings = Depends(get_settings),
) -> TokenPair:
    try:
        identity = verify_google_id_token(body.id_token, settings)
    except GoogleTokenError as exc:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, str(exc)) from exc

    try:
        tokens, _created = await auth_service.login_with_google(
            db,
            settings,
            identity.email,
            identity.sub,
            request.headers.get("user-agent"),
            client_ip(request),
            request.headers.get("x-device-id"),
        )
    except (SessionLimitError, DeviceLimitError) as exc:
        raise HTTPException(status.HTTP_409_CONFLICT, exc.message) from exc
    return tokens


@router.post("/refresh", response_model=TokenPair)
async def refresh(
    body: RefreshIn,
    request: Request,
    db: AsyncSession = Depends(get_db),
    settings: Settings = Depends(get_settings),
) -> TokenPair:
    try:
        return await auth_service.refresh_tokens(
            db,
            settings,
            body.refresh_token,
            request.headers.get("user-agent"),
            client_ip(request),
            request.headers.get("x-device-id"),
        )
    except auth_service.AuthError as exc:
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, exc.message) from exc
    except (SessionLimitError, DeviceLimitError) as exc:
        raise HTTPException(status.HTTP_409_CONFLICT, exc.message) from exc


@router.post("/logout", status_code=status.HTTP_204_NO_CONTENT)
async def logout(body: RefreshIn, db: AsyncSession = Depends(get_db)) -> None:
    await auth_service.logout(db, body.refresh_token)


@router.get("/me", response_model=UserOut)
async def me(user: User = Depends(get_current_user)) -> User:
    return user
