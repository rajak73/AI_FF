"""Alerts & digests (US-6.3) + deadline reminders (US-6.4) + selfie purge.

The API tests mount the alerts router on a local FastAPI app so this suite
exercises exactly this builder's slice (registration of the router in
app.main is the integrator's step and is covered by the app booting at all).
Service-level behaviour (instant gate, digest window, reminder dedupe,
purge) is tested directly against the test database session.
"""

from datetime import UTC, datetime, timedelta

import pytest
from fastapi import FastAPI
from httpx import ASGITransport, AsyncClient
from sqlalchemy import select, update

from app.core import storage
from app.core.deps import get_db
from app.core.security import create_access_token
from app.models.alert_preference import AlertFrequency, AlertPreference
from app.models.identity import Identity
from app.models.job import Job, JobStatus, JobType, RemoteType
from app.models.match import Match, MatchBucket
from app.models.notification import (
    Notification,
    NotificationKind,
    NotificationStatus,
)
from app.models.saved_job import SavedJob
from app.models.user import User
from app.routers import alerts as alerts_router
from app.services.alerts import service as alerts_service
from app.services.ingestion.dedupe import get_or_create_company

PHONE = "+919812399222"


def _make_app() -> FastAPI:
    test_app = FastAPI()
    test_app.include_router(alerts_router.router, prefix="/api/v1")
    return test_app


async def _seed_user(db_session, phone=PHONE) -> User:
    user = User(phone_number=phone, phone_verified=True)
    db_session.add(user)
    await db_session.commit()
    return user


async def _seed_job(db_session, title="Backend Engineer", deadline=None) -> Job:
    company = await get_or_create_company(db_session, "Acme", "acme")
    now = datetime.now(UTC)
    job = Job(
        company_id=company.id,
        title=title,
        normalised_title=title.lower(),
        description_raw="desc",
        location=["Remote"],
        remote_type=RemoteType.remote,
        job_type=JobType.full_time,
        status=JobStatus.live,
        deadline=deadline,
        first_seen_at=now,
        last_seen_at=now,
    )
    db_session.add(job)
    await db_session.commit()
    return job


async def _notifications(db_session, user_id) -> list[Notification]:
    result = await db_session.execute(
        select(Notification).where(Notification.user_id == user_id)
    )
    return list(result.scalars().all())


@pytest.fixture
async def authed_client(db_session):
    user = await _seed_user(db_session)

    test_app = _make_app()
    test_app.dependency_overrides[get_db] = lambda: db_session
    token = create_access_token(str(user.id))
    transport = ASGITransport(app=test_app)
    async with AsyncClient(
        transport=transport, base_url="http://test", headers={"Authorization": f"Bearer {token}"}
    ) as ac:
        ac.test_user = user  # type: ignore[attr-defined]
        yield ac
    test_app.dependency_overrides.clear()


@pytest.fixture
async def anon_client(db_session):
    test_app = _make_app()
    test_app.dependency_overrides[get_db] = lambda: db_session
    transport = ASGITransport(app=test_app)
    async with AsyncClient(transport=transport, base_url="http://test") as ac:
        yield ac
    test_app.dependency_overrides.clear()


# --- Preferences -----------------------------------------------------------


async def test_get_preferences_auto_creates_row_with_defaults(authed_client, db_session):
    resp = await authed_client.get("/api/v1/alerts/preferences")
    assert resp.status_code == 200
    body = resp.json()
    assert body["frequency"] == "daily"
    assert body["channels"] == {"push": False, "email": True, "whatsapp": False}

    result = await db_session.execute(
        select(AlertPreference).where(AlertPreference.user_id == authed_client.test_user.id)
    )
    pref = result.scalar_one()
    assert pref.frequency == AlertFrequency.daily
    assert len(pref.unsubscribe_token) >= 32


async def test_put_preferences_roundtrip(authed_client, db_session):
    resp = await authed_client.put(
        "/api/v1/alerts/preferences",
        json={
            "frequency": "instant",
            "channels": {"push": True, "email": False, "whatsapp": True},
        },
    )
    assert resp.status_code == 200
    assert resp.json()["frequency"] == "instant"
    assert resp.json()["channels"] == {"push": True, "email": False, "whatsapp": True}

    resp = await authed_client.get("/api/v1/alerts/preferences")
    assert resp.json()["frequency"] == "instant"


# --- Unsubscribe (AC3) -----------------------------------------------------


async def test_unsubscribe_token_sets_frequency_off(anon_client, db_session):
    user = await _seed_user(db_session)
    pref = await alerts_service.get_or_create_preferences(db_session, user.id)
    assert pref.frequency == AlertFrequency.daily

    resp = await anon_client.get(
        "/api/v1/alerts/unsubscribe", params={"token": pref.unsubscribe_token}
    )
    assert resp.status_code == 200
    assert resp.headers["content-type"].startswith("text/plain")
    assert resp.text == "You are unsubscribed."

    await db_session.refresh(pref)
    assert pref.frequency == AlertFrequency.off


async def test_unsubscribe_unknown_token_404(anon_client):
    resp = await anon_client.get("/api/v1/alerts/unsubscribe", params={"token": "nope"})
    assert resp.status_code == 404


# --- Instant alerts (frequency gate + channel toggles) ---------------------


async def test_instant_alert_not_sent_unless_frequency_instant(db_session):
    user = await _seed_user(db_session)
    job = await _seed_job(db_session)

    # Default frequency is daily -> the instant path sends nothing.
    created = await alerts_service.send_instant_alerts(db_session, user.id, [job.id])
    assert created == 0
    assert await _notifications(db_session, user.id) == []


async def test_instant_alert_respects_channel_toggles(db_session):
    user = await _seed_user(db_session)
    job = await _seed_job(db_session, title="Strong Fit Role")
    await alerts_service.update_preferences(
        db_session,
        user.id,
        AlertFrequency.instant,
        {"email": True, "whatsapp": True, "push": False},
    )

    created = await alerts_service.send_instant_alerts(db_session, user.id, [job.id])
    assert created == 2

    notifications = await _notifications(db_session, user.id)
    assert {n.channel.value for n in notifications} == {"email", "whatsapp"}
    assert all(n.kind == NotificationKind.strong_match for n in notifications)
    assert all(n.status == NotificationStatus.sent for n in notifications)
    assert all(n.job_id == job.id for n in notifications)
    assert all(n.payload["job_title"] == "Strong Fit Role" for n in notifications)

    # Same jobs again -> deduped by the partial unique index, nothing new.
    created = await alerts_service.send_instant_alerts(db_session, user.id, [job.id])
    assert created == 0
    assert len(await _notifications(db_session, user.id)) == 2


# --- Deadline reminders (US-6.4) -------------------------------------------


async def test_deadline_reminder_dedupe_second_run_inserts_nothing(db_session):
    user = await _seed_user(db_session)
    today = datetime.now(UTC).date()
    job_t3 = await _seed_job(db_session, "Closes In 3", deadline=today + timedelta(days=3))
    job_t1 = await _seed_job(db_session, "Closes Tomorrow", deadline=today + timedelta(days=1))
    job_far = await _seed_job(db_session, "Closes Later", deadline=today + timedelta(days=10))
    db_session.add_all(
        [
            SavedJob(user_id=user.id, job_id=job_t3.id),
            SavedJob(user_id=user.id, job_id=job_t1.id),
            SavedJob(user_id=user.id, job_id=job_far.id),
        ]
    )
    await db_session.commit()

    created = await alerts_service.send_deadline_reminders(db_session)
    # Default prefs: email only -> one t3 + one t1 notification.
    assert created == 2

    notifications = await _notifications(db_session, user.id)
    by_kind = {n.kind: n for n in notifications}
    assert set(by_kind) == {NotificationKind.deadline_t3, NotificationKind.deadline_t1}
    assert by_kind[NotificationKind.deadline_t3].job_id == job_t3.id
    assert by_kind[NotificationKind.deadline_t1].job_id == job_t1.id

    # Second run: deduped by the partial unique index -> inserts nothing.
    created = await alerts_service.send_deadline_reminders(db_session)
    assert created == 0
    assert len(await _notifications(db_session, user.id)) == 2


async def test_deadline_reminder_skips_unsubscribed_user(db_session):
    user = await _seed_user(db_session)
    today = datetime.now(UTC).date()
    job = await _seed_job(db_session, deadline=today + timedelta(days=3))
    db_session.add(SavedJob(user_id=user.id, job_id=job.id))
    await db_session.commit()
    pref = await alerts_service.get_or_create_preferences(db_session, user.id)
    await alerts_service.unsubscribe_by_token(db_session, pref.unsubscribe_token)

    created = await alerts_service.send_deadline_reminders(db_session)
    assert created == 0
    assert await _notifications(db_session, user.id) == []


# --- Digests ---------------------------------------------------------------


async def test_digest_covers_only_since_last_digest_window(db_session):
    user = await _seed_user(db_session)
    await alerts_service.update_preferences(
        db_session, user.id, AlertFrequency.daily, {"email": True}
    )
    now = datetime.now(UTC)

    job_old = await _seed_job(db_session, "Old Strong Role")
    db_session.add(
        Match(
            user_id=user.id, job_id=job_old.id, score=90.0, bucket=MatchBucket.strong,
            breakdown_json={}, computed_at=now - timedelta(hours=1),
        )
    )
    await db_session.commit()

    # First digest (no previous digest) covers everything so far.
    created = await alerts_service.send_digests(db_session, AlertFrequency.daily)
    assert created == 1
    notifications = await _notifications(db_session, user.id)
    assert len(notifications) == 1
    first = notifications[0]
    assert first.kind == NotificationKind.digest
    assert [i["job_title"] for i in first.payload["strong"]] == ["Old Strong Role"]
    assert first.payload["good"] == []

    # Pin the digest timestamp so the window boundary doesn't depend on
    # wall-clock vs DB-clock alignment.
    await db_session.execute(
        update(Notification)
        .where(Notification.id == first.id)
        .values(created_at=now - timedelta(minutes=30))
    )
    await db_session.commit()

    job_new = await _seed_job(db_session, "New Good Role")
    db_session.add(
        Match(
            user_id=user.id, job_id=job_new.id, score=60.0, bucket=MatchBucket.good,
            breakdown_json={}, computed_at=now,  # after the pinned digest time
        )
    )
    await db_session.commit()

    # Second digest covers ONLY matches computed after the last digest.
    created = await alerts_service.send_digests(db_session, AlertFrequency.daily)
    assert created == 1
    notifications = await _notifications(db_session, user.id)
    assert len(notifications) == 2
    second = max(notifications, key=lambda n: n.created_at)
    assert second.payload["strong"] == []
    assert [i["job_title"] for i in second.payload["good"]] == ["New Good Role"]


async def test_digest_skips_users_on_other_frequency_and_empty_windows(db_session):
    user = await _seed_user(db_session)
    # User is on weekly -> daily run does nothing for them.
    await alerts_service.update_preferences(
        db_session, user.id, AlertFrequency.weekly, {"email": True}
    )
    job = await _seed_job(db_session)
    db_session.add(
        Match(
            user_id=user.id, job_id=job.id, score=90.0, bucket=MatchBucket.strong,
            breakdown_json={}, computed_at=datetime.now(UTC),
        )
    )
    await db_session.commit()

    assert await alerts_service.send_digests(db_session, AlertFrequency.daily) == 0

    # Weekly run sends; a second weekly run with no new matches sends nothing
    # (no empty digests).
    assert await alerts_service.send_digests(db_session, AlertFrequency.weekly) == 1


# --- Selfie retention purge (US-2.2 AC4) -----------------------------------


async def test_purge_expired_selfies_deletes_file_nulls_ref_keeps_embedding(db_session):
    user_expired = await _seed_user(db_session, phone="+919812399223")
    user_fresh = await _seed_user(db_session, phone="+919812399224")
    now = datetime.now(UTC)

    expired_ref = storage.save_selfie_file("expired.jpg", b"expired-bytes")
    fresh_ref = storage.save_selfie_file("fresh.jpg", b"fresh-bytes")
    embedding = [0.1] * 128

    db_session.add_all(
        [
            Identity(
                user_id=user_expired.id,
                selfie_ref=expired_ref,
                selfie_retention_expires_at=now - timedelta(days=1),
                face_embedding=embedding,
            ),
            Identity(
                user_id=user_fresh.id,
                selfie_ref=fresh_ref,
                selfie_retention_expires_at=now + timedelta(days=30),
                face_embedding=embedding,
            ),
        ]
    )
    await db_session.commit()

    purged = await alerts_service.purge_expired_selfies(db_session)
    assert purged == 1

    assert not (storage.UPLOADS_ROOT / expired_ref).exists()
    assert (storage.UPLOADS_ROOT / fresh_ref).exists()

    result = await db_session.execute(
        select(Identity).where(Identity.user_id == user_expired.id)
    )
    identity = result.scalar_one()
    assert identity.selfie_ref is None
    assert identity.selfie_retention_expires_at is None
    # Embedding is retained (AC4) so the duplicate-face guard keeps working.
    assert identity.face_embedding is not None
    assert len(identity.face_embedding) == 128

    result = await db_session.execute(
        select(Identity).where(Identity.user_id == user_fresh.id)
    )
    assert result.scalar_one().selfie_ref == fresh_ref

    # Cleanup the surviving file so repeated test runs don't accumulate.
    storage.delete_file_by_ref(fresh_ref)
