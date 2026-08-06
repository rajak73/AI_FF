import asyncio
import logging
import re

import pytest
from httpx import ASGITransport, AsyncClient
from sqlalchemy import select
from sqlalchemy.ext.asyncio import async_sessionmaker

from app.core.deps import get_db, get_redis, get_settings
from app.core.security import create_access_token
from app.main import app
from app.models.abuse_case import AbuseCase, AbuseCaseType
from app.models.identity import Identity, VerificationLevel
from app.models.institution_domain import InstitutionDomain
from app.models.user import User
from app.services.verification import service as verification_service
from app.services.verification.provider import DevFaceProvider

# ---------------------------------------------------------------------------
# DevFaceProvider unit tests (no DB / app needed)
# ---------------------------------------------------------------------------


def _cosine_similarity(a: list[float], b: list[float]) -> float:
    return sum(x * y for x, y in zip(a, b))


def test_dev_provider_same_token_gives_identical_embedding():
    provider = DevFaceProvider(dim=128)
    e1 = provider.extract_embedding(b"jpegdata FACE:ananya moredata")
    e2 = provider.extract_embedding(b"completely different bytes FACE:ananya !!")
    assert e1 == e2
    assert _cosine_similarity(e1, e2) == pytest.approx(1.0)


def test_dev_provider_different_tokens_near_orthogonal():
    provider = DevFaceProvider(dim=128)
    e1 = provider.extract_embedding(b"FACE:ananya")
    e2 = provider.extract_embedding(b"FACE:rahul")
    assert abs(_cosine_similarity(e1, e2)) < 0.3


def test_dev_provider_embeddings_are_unit_vectors():
    provider = DevFaceProvider(dim=128)
    embedding = provider.extract_embedding(b"FACE:ananya")
    assert len(embedding) == 128
    assert sum(v * v for v in embedding) == pytest.approx(1.0)


def test_dev_provider_liveness_fail_marker():
    provider = DevFaceProvider(dim=128)
    ok = provider.verify_liveness("c1", [b"frame FACE:x", b"frame2"])
    assert ok.passed
    bad = provider.verify_liveness("c1", [b"frame", b"frame LIVENESS:FAIL", b"frame3"])
    assert not bad.passed


def test_dev_provider_challenge_prompts():
    provider = DevFaceProvider(dim=128)
    challenge = provider.start_liveness_challenge()
    assert len(challenge.prompts) == 3
    assert set(challenge.prompts) <= {"blink", "turn_left", "turn_right", "smile"}


# ---------------------------------------------------------------------------
# API tests
# ---------------------------------------------------------------------------


@pytest.fixture
async def client(db_session, redis_client, settings):
    app.dependency_overrides[get_db] = lambda: db_session
    app.dependency_overrides[get_redis] = lambda: redis_client
    app.dependency_overrides[get_settings] = lambda: settings

    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://test") as ac:
        yield ac

    app.dependency_overrides.clear()


async def _make_user(db_session, phone: str) -> User:
    user = User(phone_number=phone, phone_verified=True)
    db_session.add(user)
    await db_session.commit()
    return user


def _headers(user: User) -> dict:
    return {"Authorization": f"Bearer {create_access_token(str(user.id))}"}


def _frames(marker: str, count: int = 3) -> list:
    content = f"fakejpegbytes {marker} trailer".encode()
    return [("frames", (f"frame{i}.jpg", content, "image/jpeg")) for i in range(count)]


async def _run_liveness(client: AsyncClient, headers: dict, marker: str) -> dict:
    """Consent (idempotent) -> start -> complete; returns the complete body."""
    resp = await client.post("/api/v1/verification/consent", headers=headers)
    assert resp.status_code == 204

    resp = await client.post("/api/v1/verification/liveness/start", headers=headers)
    assert resp.status_code == 200, resp.text
    challenge_id = resp.json()["challenge_id"]

    resp = await client.post(
        "/api/v1/verification/liveness/complete",
        headers=headers,
        data={"challenge_id": challenge_id},
        files=_frames(marker),
    )
    assert resp.status_code == 200, resp.text
    return resp.json()


async def test_liveness_start_requires_consent(client, db_session):
    user = await _make_user(db_session, "+919810000001")
    resp = await client.post("/api/v1/verification/liveness/start", headers=_headers(user))
    assert resp.status_code == 403
    assert resp.json()["detail"] == "biometric_consent_required"


async def test_happy_path_liveness_verification(client, db_session):
    user = await _make_user(db_session, "+919810000002")
    body = await _run_liveness(client, _headers(user), "FACE:ananya")
    assert body["status"] == "verified"

    resp = await client.get("/api/v1/verification/status", headers=_headers(user))
    assert resp.status_code == 200
    status_body = resp.json()
    assert status_body["liveness_status"] == "passed"
    assert status_body["verification_level"] == "liveness_verified"
    assert status_body["consent_given"] is True

    identity = (
        await db_session.execute(select(Identity).where(Identity.user_id == user.id))
    ).scalar_one()
    assert identity.face_embedding is not None
    assert identity.selfie_ref is not None
    assert identity.selfie_retention_expires_at is not None

    # A second start after verification is refused.
    resp = await client.post("/api/v1/verification/liveness/start", headers=_headers(user))
    assert resp.status_code == 409
    assert resp.json()["detail"] == "already_verified"


async def test_duplicate_face_blocks_second_account(client, db_session, settings):
    """QA exit criterion (BRD §15 P3): the same face on two accounts gets the
    second account blocked, with an abuse case and a non-silent message."""
    first = await _make_user(db_session, "+919810000003")
    second = await _make_user(db_session, "+919810000004")

    body = await _run_liveness(client, _headers(first), "FACE:sameperson")
    assert body["status"] == "verified"

    body = await _run_liveness(client, _headers(second), "FACE:sameperson")
    assert body["status"] == "blocked"
    # AC5: never silent — the message names a support contact.
    assert settings.support_contact_email in body["message"]

    case = (
        await db_session.execute(
            select(AbuseCase).where(
                AbuseCase.user_id == second.id, AbuseCase.type == AbuseCaseType.duplicate_face
            )
        )
    ).scalar_one()
    first_identity = (
        await db_session.execute(select(Identity).where(Identity.user_id == first.id))
    ).scalar_one()
    assert case.evidence["matched_identity_id"] == str(first_identity.id)
    assert case.evidence["distance"] < settings.face_match_threshold
    assert len(case.evidence["pending_embedding"]) == settings.face_embedding_dim
    assert case.evidence["pending_selfie_ref"].startswith("selfies/")

    # Second account stays unverified.
    resp = await client.get("/api/v1/verification/status", headers=_headers(second))
    assert resp.json()["verification_level"] == "unverified"


async def test_duplicate_face_block_sets_selfie_retention(client, db_session, settings):
    """BUG FIX regression: a blocked (duplicate-face) attempt must set
    identities.selfie_ref + selfie_retention_expires_at, exactly like the
    success path — otherwise, if an admin later BLOCKS (rather than allows)
    the case, the raw selfie saved to disk is never picked up by
    purge_expired_selfies (which only scans identities) and sits there
    forever, violating the 90-day retention rule (BRD US-2.1 AC4)."""
    first = await _make_user(db_session, "+919810000010")
    second = await _make_user(db_session, "+919810000011")

    assert (await _run_liveness(client, _headers(first), "FACE:retention"))["status"] == "verified"
    body = await _run_liveness(client, _headers(second), "FACE:retention")
    assert body["status"] == "blocked"

    second_identity = (
        await db_session.execute(select(Identity).where(Identity.user_id == second.id))
    ).scalar_one()
    assert second_identity.selfie_ref is not None
    assert second_identity.selfie_ref.startswith("selfies/")
    assert second_identity.selfie_retention_expires_at is not None

    case = (
        await db_session.execute(
            select(AbuseCase).where(
                AbuseCase.user_id == second.id, AbuseCase.type == AbuseCaseType.duplicate_face
            )
        )
    ).scalar_one()
    # Same ref backing the case evidence and the identity row.
    assert second_identity.selfie_ref == case.evidence["pending_selfie_ref"]


async def test_repeated_duplicate_face_blocks_transition_to_manual_review(client, db_session):
    """BUG FIX regression: repeated duplicate-face attempts must not retry
    (and create a new AbuseCase / save a new selfie) forever — once
    liveness_attempts hits MAX_LIVENESS_ATTEMPTS the identity is parked in
    the same manual_review terminal state used for repeated liveness
    failures, and further attempts are refused outright."""
    first = await _make_user(db_session, "+919810000012")
    second = await _make_user(db_session, "+919810000013")
    headers = _headers(second)

    assert (await _run_liveness(client, _headers(first), "FACE:bounded"))["status"] == "verified"

    body = await _run_liveness(client, headers, "FACE:bounded")
    assert body["status"] == "blocked"
    assert body["retries_left"] == 2

    body = await _run_liveness(client, headers, "FACE:bounded")
    assert body["status"] == "blocked"
    assert body["retries_left"] == 1

    body = await _run_liveness(client, headers, "FACE:bounded")
    assert body["status"] == "manual_review"
    assert body["retries_left"] == 0

    identity = (
        await db_session.execute(select(Identity).where(Identity.user_id == second.id))
    ).scalar_one()
    assert identity.liveness_attempts == 3
    assert identity.verification_level == VerificationLevel.unverified

    # Bounded, not unlimited: only two cases (one per blocked attempt before
    # the retry limit was reached) — the attempt that trips the limit parks
    # the identity for manual review instead of opening yet another case.
    cases = (
        await db_session.execute(
            select(AbuseCase).where(
                AbuseCase.user_id == second.id, AbuseCase.type == AbuseCaseType.duplicate_face
            )
        )
    ).scalars().all()
    assert len(cases) == 2

    # Further attempts are refused outright — no more selfies, no more cases.
    resp = await client.post("/api/v1/verification/liveness/start", headers=headers)
    assert resp.status_code == 400

    cases_after = (
        await db_session.execute(
            select(AbuseCase).where(
                AbuseCase.user_id == second.id, AbuseCase.type == AbuseCaseType.duplicate_face
            )
        )
    ).scalars().all()
    assert len(cases_after) == 2


async def test_concurrent_same_face_only_one_account_verifies(db_engine, redis_client, settings):
    """BUG FIX regression (TOCTOU race): two accounts completing liveness
    with the SAME face concurrently must not both pass the duplicate-face
    check. Uses two independent AsyncSession/connections (mirroring two
    concurrent requests) so the pg_advisory_xact_lock added to
    complete_liveness actually has two Postgres backends to serialize."""
    session_factory = async_sessionmaker(db_engine, expire_on_commit=False)

    async with session_factory() as setup_session:
        first = User(phone_number="+919810000020", phone_verified=True)
        second = User(phone_number="+919810000021", phone_verified=True)
        setup_session.add_all([first, second])
        await setup_session.commit()
        first_id, second_id = first.id, second.id

    def _direct_frames(marker: str, count: int = 3) -> list[tuple[str, bytes]]:
        content = f"fakejpegbytes {marker} trailer".encode()
        return [(f"frame{i}.jpg", content) for i in range(count)]

    session1 = session_factory()
    session2 = session_factory()
    try:
        await verification_service.record_consent(session1, first_id)
        await verification_service.record_consent(session2, second_id)

        challenge1 = await verification_service.start_liveness(
            session1, redis_client, settings, first_id
        )
        challenge2 = await verification_service.start_liveness(
            session2, redis_client, settings, second_id
        )

        outcome1, outcome2 = await asyncio.gather(
            verification_service.complete_liveness(
                session1,
                redis_client,
                settings,
                first_id,
                challenge1["challenge_id"],
                _direct_frames("FACE:concurrent"),
            ),
            verification_service.complete_liveness(
                session2,
                redis_client,
                settings,
                second_id,
                challenge2["challenge_id"],
                _direct_frames("FACE:concurrent"),
            ),
        )
    finally:
        await session1.close()
        await session2.close()

    # Exactly one of the two concurrent completions must win the race.
    assert {outcome1.status, outcome2.status} == {"verified", "blocked"}

    async with session_factory() as check_session:
        result = await check_session.execute(
            select(Identity).where(Identity.user_id.in_([first_id, second_id]))
        )
        identities = result.scalars().all()

    verified_count = sum(
        1 for i in identities if i.verification_level == VerificationLevel.liveness_verified
    )
    assert verified_count == 1


async def test_different_faces_both_verify(client, db_session):
    first = await _make_user(db_session, "+919810000005")
    second = await _make_user(db_session, "+919810000006")

    assert (await _run_liveness(client, _headers(first), "FACE:persona"))["status"] == "verified"
    assert (await _run_liveness(client, _headers(second), "FACE:personb"))["status"] == "verified"


async def test_three_liveness_failures_create_manual_review_case(client, db_session):
    user = await _make_user(db_session, "+919810000007")

    body = await _run_liveness(client, _headers(user), "LIVENESS:FAIL")
    assert body["status"] == "failed"
    assert body["retries_left"] == 2

    body = await _run_liveness(client, _headers(user), "LIVENESS:FAIL")
    assert body["status"] == "failed"
    assert body["retries_left"] == 1

    body = await _run_liveness(client, _headers(user), "LIVENESS:FAIL")
    assert body["status"] == "manual_review"
    assert body["retries_left"] == 0

    case = (
        await db_session.execute(
            select(AbuseCase).where(
                AbuseCase.user_id == user.id, AbuseCase.type == AbuseCaseType.liveness_review
            )
        )
    ).scalar_one()
    assert case.evidence["attempts"] == 3


async def test_complete_rejects_bad_frames(client, db_session, redis_client):
    user = await _make_user(db_session, "+919810000008")
    headers = _headers(user)
    await client.post("/api/v1/verification/consent", headers=headers)
    resp = await client.post("/api/v1/verification/liveness/start", headers=headers)
    challenge_id = resp.json()["challenge_id"]

    # Too few frames.
    resp = await client.post(
        "/api/v1/verification/liveness/complete",
        headers=headers,
        data={"challenge_id": challenge_id},
        files=_frames("FACE:x", count=2),
    )
    assert resp.status_code == 400

    # Wrong extension.
    resp = await client.post(
        "/api/v1/verification/liveness/complete",
        headers=headers,
        data={"challenge_id": challenge_id},
        files=[("frames", (f"frame{i}.gif", b"FACE:x", "image/gif")) for i in range(3)],
    )
    assert resp.status_code == 400

    # Oversized frame.
    big = b"FACE:x" + b"0" * (2 * 1024 * 1024 + 1)
    resp = await client.post(
        "/api/v1/verification/liveness/complete",
        headers=headers,
        data={"challenge_id": challenge_id},
        files=[("frames", (f"frame{i}.jpg", big, "image/jpeg")) for i in range(3)],
    )
    assert resp.status_code == 400

    # Unknown challenge id.
    resp = await client.post(
        "/api/v1/verification/liveness/complete",
        headers=headers,
        data={"challenge_id": "not-a-real-challenge"},
        files=_frames("FACE:x"),
    )
    assert resp.status_code == 400
    assert resp.json()["detail"] == "invalid_challenge"


async def test_institution_email_allow_and_deny(client, db_session, caplog):
    user = await _make_user(db_session, "+919810000009")
    headers = _headers(user)
    db_session.add(InstitutionDomain(domain="iitb.ac.in", enabled=True, added_by="admin"))
    db_session.add(InstitutionDomain(domain="disabled.ac.in", enabled=False, added_by="admin"))
    await db_session.commit()

    # Deny: unlisted domain.
    resp = await client.post(
        "/api/v1/verification/institution/request",
        headers=headers,
        json={"email": "someone@gmail.com"},
    )
    assert resp.status_code == 400
    assert resp.json()["detail"] == "domain_not_allowed"

    # Deny: listed but disabled domain.
    resp = await client.post(
        "/api/v1/verification/institution/request",
        headers=headers,
        json={"email": "someone@disabled.ac.in"},
    )
    assert resp.status_code == 400

    # Allow: enabled domain; code is dev-logged like the phone OTP.
    with caplog.at_level(logging.INFO, logger="verification"):
        resp = await client.post(
            "/api/v1/verification/institution/request",
            headers=headers,
            json={"email": "student@iitb.ac.in"},
        )
    assert resp.status_code == 204
    match = re.search(r"DEV institution code for student@iitb\.ac\.in: (\d+)", caplog.text)
    assert match, caplog.text
    code = match.group(1)

    # Wrong code rejected.
    resp = await client.post(
        "/api/v1/verification/institution/confirm",
        headers=headers,
        json={"email": "student@iitb.ac.in", "code": "000000" if code != "000000" else "111111"},
    )
    assert resp.status_code == 400
    assert resp.json()["detail"] == "invalid_code"

    # Correct code confirms.
    resp = await client.post(
        "/api/v1/verification/institution/confirm",
        headers=headers,
        json={"email": "student@iitb.ac.in", "code": code},
    )
    assert resp.status_code == 200
    assert resp.json()["institution_verified"] is True

    resp = await client.get("/api/v1/verification/status", headers=headers)
    assert resp.json()["institution_verified"] is True
