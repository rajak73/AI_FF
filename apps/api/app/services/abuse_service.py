from __future__ import annotations

import uuid
from datetime import UTC, datetime, timedelta

from sqlalchemy import func, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import Settings
from app.models.abuse_case import AbuseCase, AbuseCaseStatus, AbuseCaseType
from app.models.audit_log import AuditLog
from app.models.identity import Identity, LivenessStatus, VerificationLevel
from app.models.refresh_token import RefreshToken
from app.models.user import User, UserStatus


class AbuseCaseError(Exception):
    def __init__(self, message: str):
        self.message = message


def write_audit_log(
    db: AsyncSession,
    actor_id: uuid.UUID | None,
    action: str,
    target_type: str,
    target_id: str | None = None,
    metadata_json: dict | None = None,
) -> None:
    # Mirrors auth_service's audit write (US-8.4 spirit: every admin action
    # and every abuse-case view leaves a trail).
    db.add(
        AuditLog(
            actor_id=actor_id,
            action=action,
            target_type=target_type,
            target_id=target_id,
            metadata_json=metadata_json or {},
        )
    )


async def list_abuse_cases(
    db: AsyncSession,
    type_filter: AbuseCaseType | None = None,
    status_filter: AbuseCaseStatus | None = None,
    limit: int = 20,
    offset: int = 0,
) -> tuple[list[AbuseCase], int]:
    conditions = []
    if type_filter is not None:
        conditions.append(AbuseCase.type == type_filter)
    if status_filter is not None:
        conditions.append(AbuseCase.status == status_filter)

    count_result = await db.execute(select(func.count(AbuseCase.id)).where(*conditions))
    total = count_result.scalar_one()

    result = await db.execute(
        select(AbuseCase)
        .where(*conditions)
        .order_by(AbuseCase.created_at.desc())
        .limit(limit)
        .offset(offset)
    )
    return list(result.scalars().all()), total


async def get_abuse_case(db: AsyncSession, case_id: uuid.UUID) -> AbuseCase | None:
    result = await db.execute(select(AbuseCase).where(AbuseCase.id == case_id))
    return result.scalar_one_or_none()


def _resolve(case: AbuseCase, status: AbuseCaseStatus, admin: User, note: str) -> None:
    case.status = status
    case.resolved_at = datetime.now(UTC)
    case.resolved_by = str(admin.id)
    case.resolution_note = note


async def block_case(db: AsyncSession, case: AbuseCase, admin: User, note: str) -> AbuseCase:
    """Admin verdict "block" (US-8.3): the offending account is blocked and
    every refresh token revoked, so all sessions die at next refresh.
    """
    if case.status != AbuseCaseStatus.open:
        raise AbuseCaseError("case_already_resolved")

    result = await db.execute(select(User).where(User.id == case.user_id))
    user = result.scalar_one_or_none()
    if user is None:
        raise AbuseCaseError("user_not_found")

    user.status = UserStatus.blocked
    await db.execute(
        update(RefreshToken)
        .where(RefreshToken.user_id == user.id, RefreshToken.revoked.is_(False))
        .values(revoked=True)
    )
    _resolve(case, AbuseCaseStatus.blocked, admin, note)
    write_audit_log(
        db,
        admin.id,
        "admin.user_block",
        target_type="user",
        target_id=str(user.id),
        metadata_json={"case_id": str(case.id), "note": note},
    )
    await db.commit()
    await db.refresh(case)
    return case


async def allow_case(
    db: AsyncSession, settings: Settings, case: AbuseCase, admin: User, note: str
) -> AbuseCase:
    """Admin verdict "allow": the signal was a false positive. For a
    duplicate_face case the verification flow parked the pending embedding
    and selfie in the case evidence instead of the identity row — allowing
    the case completes that verification now.
    """
    if case.status != AbuseCaseStatus.open:
        raise AbuseCaseError("case_already_resolved")

    if case.type == AbuseCaseType.duplicate_face:
        result = await db.execute(select(Identity).where(Identity.user_id == case.user_id))
        identity = result.scalar_one_or_none()
        if identity is None:
            identity = Identity(user_id=case.user_id)
            db.add(identity)

        evidence = case.evidence or {}
        if evidence.get("pending_embedding") is not None:
            identity.face_embedding = evidence["pending_embedding"]
        if evidence.get("pending_selfie_ref") is not None:
            identity.selfie_ref = evidence["pending_selfie_ref"]
            identity.selfie_retention_expires_at = datetime.now(UTC) + timedelta(
                days=settings.selfie_retention_days
            )
        identity.liveness_status = LivenessStatus.passed
        identity.verification_level = VerificationLevel.liveness_verified
        identity.liveness_attempts = 0
        identity.reviewed_by = str(admin.id)

    _resolve(case, AbuseCaseStatus.allowed, admin, note)
    write_audit_log(
        db,
        admin.id,
        "admin.abuse_case_allow",
        target_type="abuse_case",
        target_id=str(case.id),
        metadata_json={"user_id": str(case.user_id), "note": note},
    )
    await db.commit()
    await db.refresh(case)
    return case
