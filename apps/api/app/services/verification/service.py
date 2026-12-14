from __future__ import annotations

import hashlib
import json
import logging
import uuid
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta

from redis.asyncio import Redis
from sqlalchemy import select, text
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import Settings, get_settings
from app.core.security import generate_otp
from app.core.storage import save_selfie_file
from app.models.abuse_case import AbuseCase, AbuseCaseType
from app.models.identity import Identity, LivenessStatus, VerificationLevel
from app.models.institution_domain import InstitutionDomain
from app.services.otp_service import check_code_with_attempt_limit
from app.services.verification.provider import CHALLENGE_TTL_SECONDS, get_face_provider

logger = logging.getLogger("verification")

MAX_LIVENESS_ATTEMPTS = 3

# Fixed key for the Postgres advisory lock that serializes the face-dedupe
# check-then-write section of complete_liveness across concurrent requests
# (BUG FIX: without this, two different users completing with the same face
# could both pass the duplicate check under READ COMMITTED before either
# commits its embedding). Derived once from a stable string so every
# process/deploy computes the same key; truncated to the signed 64-bit range
# pg_advisory_xact_lock expects.
_FACE_DEDUPE_LOCK_KEY = int.from_bytes(
    hashlib.sha256(b"face_verification").digest()[:8], "big", signed=True
)


class VerificationError(Exception):
    """Base for flow errors the router maps onto contract HTTP details."""


class ConsentRequiredError(VerificationError):
    pass


class AlreadyVerifiedError(VerificationError):
    pass


class InvalidChallengeError(VerificationError):
    pass


class DomainNotAllowedError(VerificationError):
    pass


class InvalidCodeError(VerificationError):
    pass


class ManualReviewPendingError(VerificationError):
    """Raised when an identity has exhausted its verification attempts
    (liveness failures and/or duplicate-face blocks combined) and is parked
    for manual review — no further /liveness/start or /complete attempts
    are allowed until an admin resolves the case."""


@dataclass
class LivenessOutcome:
    status: str  # "verified" | "failed" | "blocked" | "manual_review"
    retries_left: int | None
    message: str


def _challenge_key(challenge_id: str) -> str:
    return f"liveness:challenge:{challenge_id}"


def _institution_code_key(user_id: uuid.UUID, email: str) -> str:
    return f"instverify:{user_id}:{email.lower()}"


def _institution_attempts_key(user_id: uuid.UUID, email: str) -> str:
    return f"instverify:attempts:{user_id}:{email.lower()}"


def _hash_code(code: str) -> str:
    return hashlib.sha256(code.encode()).hexdigest()


async def get_or_create_identity(db: AsyncSession, user_id: uuid.UUID) -> Identity:
    result = await db.execute(select(Identity).where(Identity.user_id == user_id))
    identity = result.scalar_one_or_none()
    if identity is None:
        identity = Identity(user_id=user_id)
        db.add(identity)
        await db.flush()
    return identity


async def record_consent(db: AsyncSession, user_id: uuid.UUID) -> Identity:
    """DPDP §12.1: explicit, separate biometric consent recorded before any
    capture — liveness endpoints refuse to run without it."""
    identity = await get_or_create_identity(db, user_id)
    if identity.consent_biometric_at is None:
        identity.consent_biometric_at = datetime.now(UTC)
    await db.commit()
    return identity


def _ensure_can_attempt(identity: Identity) -> None:
    if identity.consent_biometric_at is None:
        raise ConsentRequiredError
    if identity.verification_level == VerificationLevel.liveness_verified:
        raise AlreadyVerifiedError
    # Terminal manual-review state: every code path that reaches
    # MAX_LIVENESS_ATTEMPTS (liveness failures or duplicate-face blocks)
    # parks the identity here instead of allowing endless retries.
    if identity.liveness_attempts >= MAX_LIVENESS_ATTEMPTS:
        raise ManualReviewPendingError


async def start_liveness(
    db: AsyncSession, redis: Redis, settings: Settings, user_id: uuid.UUID
) -> dict:
    identity = await get_or_create_identity(db, user_id)
    _ensure_can_attempt(identity)

    provider = get_face_provider(settings)
    challenge = provider.start_liveness_challenge()

    # Server-side challenge state: /complete only accepts frames bound to a
    # live challenge id issued here (camera-only flow enforcement).
    await redis.set(
        _challenge_key(challenge.challenge_id),
        json.dumps(
            {
                "user_id": str(user_id),
                "prompts": challenge.prompts,
                "expires_at": challenge.expires_at.isoformat(),
            }
        ),
        ex=CHALLENGE_TTL_SECONDS,
    )

    if identity.liveness_status == LivenessStatus.not_started:
        identity.liveness_status = LivenessStatus.pending
    await db.commit()

    return {
        "challenge_id": challenge.challenge_id,
        "prompts": challenge.prompts,
        "expires_at": challenge.expires_at,
    }


async def _find_duplicate_face(
    db: AsyncSession, user_id: uuid.UUID, embedding: list[float], threshold: float
) -> tuple[uuid.UUID, float] | None:
    """Nearest stored embedding by pgvector cosine distance; a hit under the
    threshold means this face already belongs to another account."""
    distance = Identity.face_embedding.cosine_distance(embedding)
    result = await db.execute(
        select(Identity.id, distance.label("distance"))
        .where(Identity.face_embedding.is_not(None), Identity.user_id != user_id)
        .order_by(distance)
        .limit(1)
    )
    row = result.first()
    if row is None or row.distance is None or row.distance >= threshold:
        return None
    return row.id, float(row.distance)


async def complete_liveness(
    db: AsyncSession,
    redis: Redis,
    settings: Settings,
    user_id: uuid.UUID,
    challenge_id: str,
    frames: list[tuple[str, bytes]],
) -> LivenessOutcome:
    """Verify liveness frames, then run face dedupe (design §1 flow steps
    3–4). `frames` is a list of (filename, content) pairs, router-validated.
    """
    identity = await get_or_create_identity(db, user_id)
    _ensure_can_attempt(identity)

    raw = await redis.get(_challenge_key(challenge_id))
    if raw is None:
        raise InvalidChallengeError
    challenge_state = json.loads(raw)
    if challenge_state.get("user_id") != str(user_id):
        raise InvalidChallengeError
    # Single-use: a challenge can never be replayed with different frames.
    await redis.delete(_challenge_key(challenge_id))

    provider = get_face_provider(settings)
    result = provider.verify_liveness(challenge_id, [content for _, content in frames])

    if not result.passed:
        identity.liveness_attempts += 1
        if identity.liveness_attempts >= MAX_LIVENESS_ATTEMPTS:
            # 3rd failure => park for manual review (AC: no endless retries).
            identity.liveness_status = LivenessStatus.pending
            if identity.liveness_attempts == MAX_LIVENESS_ATTEMPTS:
                db.add(
                    AbuseCase(
                        user_id=user_id,
                        type=AbuseCaseType.liveness_review,
                        evidence={
                            "attempts": identity.liveness_attempts,
                            "reason": result.reason,
                        },
                    )
                )
            await db.commit()
            return LivenessOutcome(
                status="manual_review",
                retries_left=0,
                message=(
                    "We couldn't verify liveness after 3 attempts. Your verification has "
                    "been sent for manual review — we'll get back to you soon."
                ),
            )
        identity.liveness_status = LivenessStatus.failed
        await db.commit()
        retries_left = MAX_LIVENESS_ATTEMPTS - identity.liveness_attempts
        return LivenessOutcome(
            status="failed",
            retries_left=retries_left,
            message=f"Liveness check failed. You have {retries_left} attempt(s) left.",
        )

    # Liveness passed: extract the embedding from the best (first) frame and
    # dedupe against every stored embedding before persisting anything.
    best_filename, best_content = frames[0]
    embedding = provider.extract_embedding(best_content)

    # Serialize the dedupe-check-then-write section across ALL concurrent
    # completions: two different users completing with the SAME face could
    # otherwise both pass the duplicate SELECT below (READ COMMITTED, no
    # locking) before either commits its embedding, and both would end up
    # liveness_verified. pg_advisory_xact_lock is transaction-scoped — it
    # releases automatically on this transaction's commit/rollback, so there
    # is no manual unlock and nothing to leak across pooled connections.
    # Known tradeoff: this funnels every verification completion through one
    # lock scope; acceptable at dev/QA scale and not worth partitioning
    # per-embedding here.
    await db.execute(text("SELECT pg_advisory_xact_lock(:key)"), {"key": _FACE_DEDUPE_LOCK_KEY})

    duplicate = await _find_duplicate_face(db, user_id, embedding, settings.face_match_threshold)
    if duplicate is not None:
        matched_identity_id, dist = duplicate
        # Keep the pending evidence so an admin "allow" can complete the
        # verification later without re-capturing (contract §10 admin allow).
        pending_selfie_ref = save_selfie_file(best_filename, best_content)
        identity.liveness_attempts += 1
        # Retention applies to every raw selfie we persist regardless of how
        # this case is eventually resolved — otherwise a selfie saved here
        # that an admin later BLOCKS (never "allows") would never land on
        # identities.selfie_ref and purge_expired_selfies (which only scans
        # identities) would never delete it, violating the 90-day retention
        # rule (BRD US-2.1 AC4). If the case is later allowed instead, the
        # admin allow-flow overwrites these with the same values.
        identity.selfie_ref = pending_selfie_ref
        identity.selfie_retention_expires_at = datetime.now(UTC) + timedelta(
            days=settings.selfie_retention_days
        )

        if identity.liveness_attempts >= MAX_LIVENESS_ATTEMPTS:
            # Mirror the liveness-failure terminal-state pattern (see the
            # `not result.passed` branch above) instead of letting duplicate
            # -face attempts retry indefinitely — each retry would otherwise
            # save a new selfie to disk and open a new abuse case forever.
            identity.liveness_status = LivenessStatus.pending
            await db.commit()
            return LivenessOutcome(
                status="manual_review",
                retries_left=0,
                message=(
                    "We couldn't verify your account after multiple attempts. Your "
                    "verification has been sent for manual review — we'll get back to "
                    "you soon."
                ),
            )

        db.add(
            AbuseCase(
                user_id=user_id,
                type=AbuseCaseType.duplicate_face,
                evidence={
                    "matched_identity_id": str(matched_identity_id),
                    "distance": dist,
                    "pending_embedding": embedding,
                    "pending_selfie_ref": pending_selfie_ref,
                },
            )
        )
        identity.liveness_status = LivenessStatus.passed
        await db.commit()
        retries_left = MAX_LIVENESS_ATTEMPTS - identity.liveness_attempts
        # AC5: never a silent block — clear message with support contact.
        return LivenessOutcome(
            status="blocked",
            retries_left=retries_left,
            message=(
                "We couldn't verify your account: this face is already linked to another "
                f"account. If you believe this is a mistake, contact "
                f"{settings.support_contact_email}."
            ),
        )

    identity.face_embedding = embedding
    identity.selfie_ref = save_selfie_file(best_filename, best_content)
    identity.selfie_retention_expires_at = datetime.now(UTC) + timedelta(
        days=settings.selfie_retention_days
    )
    identity.liveness_status = LivenessStatus.passed
    identity.verification_level = VerificationLevel.liveness_verified
    await db.commit()
    return LivenessOutcome(
        status="verified",
        retries_left=None,
        message="You're verified. The Verified badge now shows on your profile.",
    )


async def get_verification_status(db: AsyncSession, user_id: uuid.UUID) -> dict:
    result = await db.execute(select(Identity).where(Identity.user_id == user_id))
    identity = result.scalar_one_or_none()
    if identity is None:
        return {
            "liveness_status": LivenessStatus.not_started,
            "verification_level": VerificationLevel.unverified,
            "institution_verified": False,
            "attempts_used": 0,
            "consent_given": False,
        }
    return {
        "liveness_status": identity.liveness_status,
        "verification_level": identity.verification_level,
        "institution_verified": identity.institution_verified,
        "attempts_used": identity.liveness_attempts,
        "consent_given": identity.consent_biometric_at is not None,
    }


async def request_institution_email(
    db: AsyncSession, redis: Redis, settings: Settings, user_id: uuid.UUID, email: str
) -> None:
    """US-2.3: OTP-style code to an allowlisted institutional email address
    (dev-logged, mirroring the phone-OTP dev flow)."""
    domain = email.rsplit("@", 1)[-1].lower()
    result = await db.execute(
        select(InstitutionDomain).where(
            InstitutionDomain.domain == domain, InstitutionDomain.enabled.is_(True)
        )
    )
    if result.scalar_one_or_none() is None:
        raise DomainNotAllowedError

    code = generate_otp(settings.otp_length)
    await redis.set(
        _institution_code_key(user_id, email), _hash_code(code), ex=settings.otp_ttl_seconds
    )
    await redis.delete(_institution_attempts_key(user_id, email))

    if settings.log_dev_codes:
        logger.info("DEV institution code for %s: %s", email, code)


async def confirm_institution_email(
    db: AsyncSession,
    redis: Redis,
    user_id: uuid.UUID,
    email: str,
    code: str,
    settings: Settings | None = None,
) -> Identity:
    settings = settings or get_settings()
    ok = await check_code_with_attempt_limit(
        redis,
        _institution_code_key(user_id, email),
        _institution_attempts_key(user_id, email),
        code,
        _hash_code,
        settings.otp_max_verify_attempts,
        settings.otp_ttl_seconds,
    )
    if not ok:
        raise InvalidCodeError

    identity = await get_or_create_identity(db, user_id)
    identity.institution_verified = True
    await db.commit()
    return identity
