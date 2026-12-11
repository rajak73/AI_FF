from fastapi import APIRouter, Depends, File, Form, HTTPException, Response, UploadFile, status
from redis.asyncio import Redis
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import Settings
from app.core.deps import get_current_user, get_db, get_redis, get_settings
from app.models.user import User
from app.schemas.verification import (
    InstitutionConfirmIn,
    InstitutionConfirmOut,
    InstitutionEmailIn,
    LivenessCompleteOut,
    LivenessStartOut,
    VerificationStatusOut,
)
from app.services.verification import service as verification_service

router = APIRouter(prefix="/verification", tags=["verification"])

MIN_FRAMES = 3
MAX_FRAME_SIZE_BYTES = 2 * 1024 * 1024
ALLOWED_FRAME_EXTENSIONS = (".jpg", ".jpeg", ".png")


@router.post("/consent", status_code=status.HTTP_204_NO_CONTENT)
async def give_biometric_consent(
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> Response:
    await verification_service.record_consent(db, user.id)
    return Response(status_code=status.HTTP_204_NO_CONTENT)


def _map_gate_errors(exc: verification_service.VerificationError) -> HTTPException:
    if isinstance(exc, verification_service.ConsentRequiredError):
        return HTTPException(status.HTTP_403_FORBIDDEN, "biometric_consent_required")
    if isinstance(exc, verification_service.AlreadyVerifiedError):
        return HTTPException(status.HTTP_409_CONFLICT, "already_verified")
    if isinstance(exc, verification_service.InvalidChallengeError):
        return HTTPException(status.HTTP_400_BAD_REQUEST, "invalid_challenge")
    return HTTPException(status.HTTP_400_BAD_REQUEST, "verification_error")


@router.post("/liveness/start", response_model=LivenessStartOut)
async def start_liveness(
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
    redis: Redis = Depends(get_redis),
    settings: Settings = Depends(get_settings),
) -> LivenessStartOut:
    try:
        challenge = await verification_service.start_liveness(db, redis, settings, user.id)
    except verification_service.VerificationError as exc:
        raise _map_gate_errors(exc) from exc
    return LivenessStartOut(**challenge)


@router.post("/liveness/complete", response_model=LivenessCompleteOut)
async def complete_liveness(
    challenge_id: str = Form(),
    frames: list[UploadFile] = File(),
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
    redis: Redis = Depends(get_redis),
    settings: Settings = Depends(get_settings),
) -> LivenessCompleteOut:
    if len(frames) < MIN_FRAMES:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "At least 3 frames are required.")

    frame_payloads: list[tuple[str, bytes]] = []
    for frame in frames:
        if not frame.filename or not frame.filename.lower().endswith(ALLOWED_FRAME_EXTENSIONS):
            raise HTTPException(status.HTTP_400_BAD_REQUEST, "Only JPEG or PNG frames are accepted.")
        content = await frame.read()
        if len(content) > MAX_FRAME_SIZE_BYTES:
            raise HTTPException(status.HTTP_400_BAD_REQUEST, "Each frame must be 2 MB or smaller.")
        frame_payloads.append((frame.filename, content))

    try:
        outcome = await verification_service.complete_liveness(
            db, redis, settings, user.id, challenge_id, frame_payloads
        )
    except verification_service.VerificationError as exc:
        raise _map_gate_errors(exc) from exc

    return LivenessCompleteOut(
        status=outcome.status, retries_left=outcome.retries_left, message=outcome.message
    )


@router.get("/status", response_model=VerificationStatusOut)
async def get_status(
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> VerificationStatusOut:
    return VerificationStatusOut(**await verification_service.get_verification_status(db, user.id))


@router.post("/institution/request", status_code=status.HTTP_204_NO_CONTENT)
async def request_institution_verification(
    payload: InstitutionEmailIn,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
    redis: Redis = Depends(get_redis),
    settings: Settings = Depends(get_settings),
) -> Response:
    try:
        await verification_service.request_institution_email(
            db, redis, settings, user.id, payload.email
        )
    except verification_service.DomainNotAllowedError as exc:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "domain_not_allowed") from exc
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.post("/institution/confirm", response_model=InstitutionConfirmOut)
async def confirm_institution_verification(
    payload: InstitutionConfirmIn,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
    redis: Redis = Depends(get_redis),
    settings: Settings = Depends(get_settings),
) -> InstitutionConfirmOut:
    try:
        identity = await verification_service.confirm_institution_email(
            db, redis, user.id, payload.email, payload.code, settings
        )
    except verification_service.InvalidCodeError as exc:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "invalid_code") from exc
    return InstitutionConfirmOut(institution_verified=identity.institution_verified)
