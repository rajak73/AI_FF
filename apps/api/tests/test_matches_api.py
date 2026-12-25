from datetime import UTC, datetime, timedelta

import pytest
from httpx import ASGITransport, AsyncClient

from app.core.deps import get_db
from app.core.security import create_access_token
from app.main import app
from app.models.job import Job, JobStatus, JobType, RemoteType
from app.models.match import Match, MatchBucket
from app.models.user import User
from app.services.ingestion.dedupe import get_or_create_company

PHONE = "+919812399111"


async def _seed_job(db_session, title="Backend Engineer"):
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
        first_seen_at=now,
        last_seen_at=now,
    )
    db_session.add(job)
    await db_session.flush()
    return job


@pytest.fixture
async def authed_client(db_session):
    user = User(phone_number=PHONE, phone_verified=True)
    db_session.add(user)
    await db_session.flush()
    await db_session.commit()

    app.dependency_overrides[get_db] = lambda: db_session
    token = create_access_token(str(user.id))
    transport = ASGITransport(app=app)
    async with AsyncClient(
        transport=transport, base_url="http://test", headers={"Authorization": f"Bearer {token}"}
    ) as ac:
        ac.test_user = user  # type: ignore[attr-defined]
        yield ac
    app.dependency_overrides.clear()


async def test_feed_returns_matches_sorted_by_bucket_then_score(authed_client, db_session):
    user = authed_client.test_user
    job_strong = await _seed_job(db_session, "Strong Fit Role")
    job_weak = await _seed_job(db_session, "Weak Fit Role")
    now = datetime.now(UTC)
    db_session.add_all(
        [
            Match(
                user_id=user.id, job_id=job_weak.id, score=20.0, bucket=MatchBucket.weak,
                breakdown_json={}, computed_at=now,
            ),
            Match(
                user_id=user.id, job_id=job_strong.id, score=90.0, bucket=MatchBucket.strong,
                breakdown_json={}, computed_at=now,
            ),
        ]
    )
    await db_session.commit()

    resp = await authed_client.get("/api/v1/feed")
    assert resp.status_code == 200
    body = resp.json()
    assert body["total"] == 2
    assert body["items"][0]["job"]["title"] == "Strong Fit Role"
    assert body["items"][0]["match"]["bucket"] == "strong"


async def test_feed_orders_and_pages_in_the_database(authed_client, db_session):
    user = authed_client.test_user
    now = datetime.now(UTC)
    # (title, bucket, score, computed minutes ago) in the order the feed must return them.
    expected = [
        ("Strong 90", MatchBucket.strong, 90.0, 5),
        ("Strong 70 newer", MatchBucket.strong, 70.0, 1),
        ("Strong 70 older", MatchBucket.strong, 70.0, 9),
        ("Good 99", MatchBucket.good, 99.0, 1),
        ("Stretch 50", MatchBucket.stretch, 50.0, 1),
    ]
    for title, bucket, score, minutes_ago in reversed(expected):
        job = await _seed_job(db_session, title)
        db_session.add(
            Match(
                user_id=user.id, job_id=job.id, score=score, bucket=bucket,
                breakdown_json={}, computed_at=now - timedelta(minutes=minutes_ago),
            )
        )
    await db_session.commit()

    titles = []
    for offset in (0, 2, 4):
        resp = await authed_client.get("/api/v1/feed", params={"limit": 2, "offset": offset})
        assert resp.status_code == 200
        assert resp.json()["total"] == 5
        titles += [item["job"]["title"] for item in resp.json()["items"]]

    assert titles == [title for title, *_ in expected]


async def test_feed_filters_by_bucket(authed_client, db_session):
    user = authed_client.test_user
    job = await _seed_job(db_session)
    db_session.add(
        Match(
            user_id=user.id, job_id=job.id, score=90.0, bucket=MatchBucket.strong,
            breakdown_json={}, computed_at=datetime.now(UTC),
        )
    )
    await db_session.commit()

    resp = await authed_client.get("/api/v1/feed", params={"bucket": "weak"})
    assert resp.json()["total"] == 0

    resp = await authed_client.get("/api/v1/feed", params={"bucket": "strong"})
    assert resp.json()["total"] == 1


async def test_get_job_match_returns_breakdown(authed_client, db_session):
    user = authed_client.test_user
    job = await _seed_job(db_session)
    db_session.add(
        Match(
            user_id=user.id, job_id=job.id, score=64.5, bucket=MatchBucket.good,
            breakdown_json={"skills": {"matched_skills": ["Python"]}}, computed_at=datetime.now(UTC),
        )
    )
    await db_session.commit()

    resp = await authed_client.get(f"/api/v1/jobs/{job.id}/match")
    assert resp.status_code == 200
    body = resp.json()
    assert body["score"] == 64.5
    assert body["breakdown_json"]["skills"]["matched_skills"] == ["Python"]


async def test_get_job_match_404_when_not_computed_yet(authed_client, db_session):
    job = await _seed_job(db_session)
    await db_session.commit()

    resp = await authed_client.get(f"/api/v1/jobs/{job.id}/match")
    assert resp.status_code == 404


async def test_save_and_unsave_job(authed_client, db_session):
    job = await _seed_job(db_session)
    await db_session.commit()

    resp = await authed_client.post(f"/api/v1/jobs/{job.id}/save")
    assert resp.status_code == 204

    resp = await authed_client.get("/api/v1/saved-jobs")
    assert resp.status_code == 200
    assert len(resp.json()) == 1
    assert resp.json()[0]["job"]["id"] == str(job.id)

    resp = await authed_client.delete(f"/api/v1/jobs/{job.id}/save")
    assert resp.status_code == 204

    resp = await authed_client.get("/api/v1/saved-jobs")
    assert resp.json() == []


async def test_save_job_is_idempotent(authed_client, db_session):
    job = await _seed_job(db_session)
    await db_session.commit()

    await authed_client.post(f"/api/v1/jobs/{job.id}/save")
    resp = await authed_client.post(f"/api/v1/jobs/{job.id}/save")
    assert resp.status_code == 204

    resp = await authed_client.get("/api/v1/saved-jobs")
    assert len(resp.json()) == 1


async def test_feed_marks_new_jobs_since_last_visit(authed_client, db_session):
    user = authed_client.test_user
    job = await _seed_job(db_session)
    db_session.add(
        Match(
            user_id=user.id, job_id=job.id, score=80.0, bucket=MatchBucket.strong,
            breakdown_json={}, computed_at=datetime.now(UTC),
        )
    )
    await db_session.commit()

    # No previous visit recorded yet -> nothing is flagged "new".
    resp = await authed_client.get("/api/v1/feed")
    assert resp.json()["items"][0]["is_new"] is False

    # A second visit sees the same job as not-new (it existed before the
    # first /feed call updated last_active_at).
    resp = await authed_client.get("/api/v1/feed")
    assert resp.json()["items"][0]["is_new"] is False
