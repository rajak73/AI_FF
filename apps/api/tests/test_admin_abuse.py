from datetime import UTC, datetime, timedelta

import pytest
from httpx import ASGITransport, AsyncClient
from sqlalchemy import select

from app.core.deps import get_db, get_redis, get_settings
from app.core.security import create_access_token, hash_token
from app.main import app
from app.models.abuse_case import AbuseCase, AbuseCaseStatus, AbuseCaseType
from app.models.audit_log import AuditLog
from app.models.identity import Identity, LivenessStatus, VerificationLevel
from app.models.institution_domain import InstitutionDomain
from app.models.refresh_token import RefreshToken
from app.models.user import User, UserStatus


async def _make_client(db_session, redis_client, settings, is_admin: bool):
    user = User(phone_number="+919812399999", phone_verified=True, is_admin=is_admin)
    db_session.add(user)
    await db_session.flush()
    await db_session.commit()

    app.dependency_overrides[get_db] = lambda: db_session
    app.dependency_overrides[get_redis] = lambda: redis_client
    app.dependency_overrides[get_settings] = lambda: settings

    token = create_access_token(str(user.id))
    transport = ASGITransport(app=app)
    return AsyncClient(
        transport=transport, base_url="http://test", headers={"Authorization": f"Bearer {token}"}
    )


@pytest.fixture
async def admin_client(db_session, redis_client, settings):
    client = await _make_client(db_session, redis_client, settings, is_admin=True)
    async with client as ac:
        yield ac
    app.dependency_overrides.clear()


@pytest.fixture
async def non_admin_client(db_session, redis_client, settings):
    client = await _make_client(db_session, redis_client, settings, is_admin=False)
    async with client as ac:
        yield ac
    app.dependency_overrides.clear()


async def _make_target_user(db_session, phone: str = "+919812300001") -> User:
    user = User(phone_number=phone, phone_verified=True)
    db_session.add(user)
    await db_session.commit()
    await db_session.refresh(user)
    return user


async def _make_case(
    db_session,
    user: User,
    type_: AbuseCaseType = AbuseCaseType.session_anomaly,
    status: AbuseCaseStatus = AbuseCaseStatus.open,
    evidence: dict | None = None,
    created_at: datetime | None = None,
) -> AbuseCase:
    case = AbuseCase(user_id=user.id, type=type_, status=status, evidence=evidence or {})
    if created_at is not None:
        case.created_at = created_at
    db_session.add(case)
    await db_session.commit()
    await db_session.refresh(case)
    return case


async def test_non_admin_is_forbidden(non_admin_client):
    resp = await non_admin_client.get("/api/v1/admin/abuse-cases")
    assert resp.status_code == 403


async def test_list_abuse_cases_filters_and_orders(admin_client, db_session):
    user = await _make_target_user(db_session)
    older = datetime.now(UTC) - timedelta(hours=2)
    newer = datetime.now(UTC) - timedelta(hours=1)
    case_dup = await _make_case(
        db_session, user, type_=AbuseCaseType.duplicate_face, created_at=older
    )
    case_anom = await _make_case(
        db_session, user, type_=AbuseCaseType.session_anomaly, created_at=newer
    )
    await _make_case(
        db_session,
        user,
        type_=AbuseCaseType.liveness_review,
        status=AbuseCaseStatus.allowed,
        created_at=newer,
    )

    resp = await admin_client.get("/api/v1/admin/abuse-cases")
    assert resp.status_code == 200
    body = resp.json()
    assert body["total"] == 3
    assert len(body["items"]) == 3
    # created_at desc: the older duplicate_face case comes last.
    assert body["items"][-1]["id"] == str(case_dup.id)

    resp = await admin_client.get("/api/v1/admin/abuse-cases?type_filter=duplicate_face")
    body = resp.json()
    assert body["total"] == 1
    assert body["items"][0]["id"] == str(case_dup.id)

    resp = await admin_client.get("/api/v1/admin/abuse-cases?status_filter=open")
    body = resp.json()
    assert body["total"] == 2
    assert {item["id"] for item in body["items"]} == {str(case_dup.id), str(case_anom.id)}

    resp = await admin_client.get("/api/v1/admin/abuse-cases?type_filter=not_a_type")
    assert resp.status_code == 422


async def test_list_view_is_audit_logged(admin_client, db_session):
    user = await _make_target_user(db_session)
    await _make_case(db_session, user, type_=AbuseCaseType.duplicate_face)
    await _make_case(db_session, user, type_=AbuseCaseType.session_anomaly)

    resp = await admin_client.get(
        "/api/v1/admin/abuse-cases?type_filter=duplicate_face&status_filter=open&limit=5&offset=0"
    )
    assert resp.status_code == 200
    body = resp.json()
    assert body["total"] == 1

    result = await db_session.execute(
        select(AuditLog).where(AuditLog.action == "admin.abuse_case_list_view")
    )
    logs = list(result.scalars().all())
    assert len(logs) == 1
    log = logs[0]
    assert log.target_type == "abuse_case"
    assert log.target_id is None
    assert log.metadata_json["filters"] == {
        "type_filter": "duplicate_face",
        "status_filter": "open",
        "limit": 5,
        "offset": 0,
    }
    assert log.metadata_json["result_count"] == 1


async def test_detail_view_is_audit_logged(admin_client, db_session):
    user = await _make_target_user(db_session)
    case = await _make_case(db_session, user, evidence={"ips": ["1.2.3.4", "5.6.7.8"]})

    resp = await admin_client.get(f"/api/v1/admin/abuse-cases/{case.id}")
    assert resp.status_code == 200
    assert resp.json()["evidence"] == {"ips": ["1.2.3.4", "5.6.7.8"]}

    result = await db_session.execute(
        select(AuditLog).where(AuditLog.action == "admin.abuse_case_view")
    )
    logs = list(result.scalars().all())
    assert len(logs) == 1
    assert logs[0].target_id == str(case.id)


async def test_block_flips_user_status_revokes_tokens_and_audits(admin_client, db_session):
    user = await _make_target_user(db_session)
    expires = datetime.now(UTC) + timedelta(days=30)
    db_session.add_all(
        [
            RefreshToken(user_id=user.id, token_hash=hash_token("tok-1"), expires_at=expires),
            RefreshToken(user_id=user.id, token_hash=hash_token("tok-2"), expires_at=expires),
        ]
    )
    await db_session.commit()
    case = await _make_case(db_session, user, type_=AbuseCaseType.duplicate_face)

    resp = await admin_client.post(
        f"/api/v1/admin/abuse-cases/{case.id}/block", json={"note": "confirmed duplicate"}
    )
    assert resp.status_code == 200
    body = resp.json()
    assert body["status"] == "blocked"
    assert body["resolution_note"] == "confirmed duplicate"
    assert body["resolved_at"] is not None
    assert body["resolved_by"] is not None

    await db_session.refresh(user)
    assert user.status == UserStatus.blocked

    result = await db_session.execute(
        select(RefreshToken).where(RefreshToken.user_id == user.id)
    )
    tokens = list(result.scalars().all())
    assert len(tokens) == 2
    assert all(token.revoked for token in tokens)

    result = await db_session.execute(select(AuditLog).where(AuditLog.action == "admin.user_block"))
    logs = list(result.scalars().all())
    assert len(logs) == 1
    assert logs[0].target_id == str(user.id)
    assert logs[0].metadata_json["case_id"] == str(case.id)
    assert logs[0].metadata_json["note"] == "confirmed duplicate"

    # A resolved case cannot be actioned again.
    resp = await admin_client.post(
        f"/api/v1/admin/abuse-cases/{case.id}/allow", json={"note": "oops"}
    )
    assert resp.status_code == 409


async def test_allow_duplicate_face_completes_verification(admin_client, db_session):
    user = await _make_target_user(db_session)
    identity = Identity(
        user_id=user.id,
        liveness_status=LivenessStatus.pending,
        liveness_attempts=2,
    )
    db_session.add(identity)
    await db_session.commit()

    embedding = [0.01 * i for i in range(128)]
    case = await _make_case(
        db_session,
        user,
        type_=AbuseCaseType.duplicate_face,
        evidence={
            "pending_embedding": embedding,
            "pending_selfie_ref": "selfies/abc.jpg",
            "matched_identity_id": "irrelevant",
            "score": 0.97,
        },
    )

    resp = await admin_client.post(
        f"/api/v1/admin/abuse-cases/{case.id}/allow", json={"note": "false positive"}
    )
    assert resp.status_code == 200
    body = resp.json()
    assert body["status"] == "allowed"
    assert body["resolution_note"] == "false positive"
    assert body["resolved_at"] is not None

    await db_session.refresh(identity)
    assert identity.face_embedding is not None
    assert len(identity.face_embedding) == 128
    assert float(identity.face_embedding[1]) == pytest.approx(0.01, abs=1e-6)
    assert identity.selfie_ref == "selfies/abc.jpg"
    assert identity.selfie_retention_expires_at is not None
    assert identity.liveness_status == LivenessStatus.passed
    assert identity.verification_level == VerificationLevel.liveness_verified
    assert identity.liveness_attempts == 0

    result = await db_session.execute(
        select(AuditLog).where(AuditLog.action == "admin.abuse_case_allow")
    )
    logs = list(result.scalars().all())
    assert len(logs) == 1
    assert logs[0].target_id == str(case.id)

    # The user stays active — allow never blocks.
    await db_session.refresh(user)
    assert user.status == UserStatus.active


async def test_institution_domain_crud_and_duplicate_409(admin_client, db_session):
    resp = await admin_client.post(
        "/api/v1/admin/institution-domains", json={"domain": "IITB.ac.in"}
    )
    assert resp.status_code == 201
    body = resp.json()
    assert body["domain"] == "iitb.ac.in"  # stored lowercase
    assert body["enabled"] is True
    domain_id = body["id"]

    resp = await admin_client.get("/api/v1/admin/institution-domains")
    assert resp.status_code == 200
    assert [d["domain"] for d in resp.json()] == ["iitb.ac.in"]

    # Duplicate (case-insensitively) -> 409.
    resp = await admin_client.post(
        "/api/v1/admin/institution-domains", json={"domain": "iitb.AC.IN"}
    )
    assert resp.status_code == 409

    resp = await admin_client.delete(f"/api/v1/admin/institution-domains/{domain_id}")
    assert resp.status_code == 204

    result = await db_session.execute(select(InstitutionDomain))
    assert list(result.scalars().all()) == []

    resp = await admin_client.delete(f"/api/v1/admin/institution-domains/{domain_id}")
    assert resp.status_code == 404
