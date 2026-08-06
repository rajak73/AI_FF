from datetime import UTC, datetime

import pytest
from httpx import ASGITransport, AsyncClient

from app.core.deps import get_db
from app.core.security import create_access_token
from app.main import app
from app.models.job import Job, JobStatus, JobType
from app.models.match import Match, MatchBucket
from app.models.user import User
from app.services.ingestion.dedupe import get_or_create_company


@pytest.fixture
async def client(db_session):
    app.dependency_overrides[get_db] = lambda: db_session
    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://test") as ac:
        yield ac
    app.dependency_overrides.clear()


async def _seed_job(db_session, title, job_type=JobType.full_time, status=JobStatus.live):
    company = await get_or_create_company(db_session, "Acme", "acme")
    now = datetime.now(UTC)
    job = Job(
        company_id=company.id,
        title=title,
        normalised_title=title.lower(),
        description_raw="desc",
        location=["Remote"],
        job_type=job_type,
        status=status,
        first_seen_at=now,
        last_seen_at=now,
    )
    db_session.add(job)
    await db_session.flush()
    await db_session.commit()
    return job


async def test_list_jobs_only_returns_live_jobs(client, db_session):
    await _seed_job(db_session, "Backend Engineer")
    await _seed_job(db_session, "Expired Role", status=JobStatus.expired)

    resp = await client.get("/api/v1/jobs")
    assert resp.status_code == 200
    body = resp.json()
    assert body["total"] == 1
    assert body["items"][0]["title"] == "Backend Engineer"


async def test_list_jobs_filters_by_keyword(client, db_session):
    await _seed_job(db_session, "Backend Engineer")
    await _seed_job(db_session, "Product Designer")

    resp = await client.get("/api/v1/jobs", params={"keyword": "backend"})
    assert resp.status_code == 200
    body = resp.json()
    assert body["total"] == 1
    assert body["items"][0]["title"] == "Backend Engineer"


async def test_list_jobs_filters_by_job_type(client, db_session):
    await _seed_job(db_session, "Intern Role", job_type=JobType.internship)
    await _seed_job(db_session, "Full Time Role", job_type=JobType.full_time)

    resp = await client.get("/api/v1/jobs", params={"job_type": "internship"})
    body = resp.json()
    assert body["total"] == 1
    assert body["items"][0]["title"] == "Intern Role"


async def test_get_job_by_id(client, db_session):
    job = await _seed_job(db_session, "Backend Engineer")

    resp = await client.get(f"/api/v1/jobs/{job.id}")
    assert resp.status_code == 200
    assert resp.json()["title"] == "Backend Engineer"


async def test_get_job_not_found(client):
    resp = await client.get("/api/v1/jobs/00000000-0000-0000-0000-000000000000")
    assert resp.status_code == 404


async def test_get_job_not_live_returns_404(client, db_session):
    """A deep link (US-6.3 AC2) to a since-expired/quarantined job should
    404 rather than render stale job data.
    """
    job = await _seed_job(db_session, "Expired Role", status=JobStatus.expired)

    resp = await client.get(f"/api/v1/jobs/{job.id}")
    assert resp.status_code == 404


async def test_list_jobs_fit_bucket_filter_requires_auth(client, db_session):
    """Without an authenticated caller, fit_bucket has nothing to filter
    against — it's silently ignored rather than erroring, since job search
    must keep working for anonymous users (US-6.2 is not auth-gated).
    """
    await _seed_job(db_session, "Backend Engineer")

    resp = await client.get("/api/v1/jobs", params={"fit_bucket": "strong"})
    assert resp.status_code == 200
    assert resp.json()["total"] == 1  # unfiltered — no user, so no match rows to filter by


async def test_list_jobs_fit_bucket_filter_with_auth(db_session):
    user = User(phone_number="+919812344000", phone_verified=True)
    db_session.add(user)
    await db_session.flush()
    await db_session.commit()

    strong_job = await _seed_job(db_session, "Strong Fit Role")
    weak_job = await _seed_job(db_session, "Weak Fit Role")
    db_session.add_all(
        [
            Match(
                user_id=user.id, job_id=strong_job.id, score=90.0, bucket=MatchBucket.strong,
                breakdown_json={}, computed_at=datetime.now(UTC),
            ),
            Match(
                user_id=user.id, job_id=weak_job.id, score=10.0, bucket=MatchBucket.weak,
                breakdown_json={}, computed_at=datetime.now(UTC),
            ),
        ]
    )
    await db_session.commit()

    app.dependency_overrides[get_db] = lambda: db_session
    token = create_access_token(str(user.id))
    transport = ASGITransport(app=app)
    async with AsyncClient(
        transport=transport, base_url="http://test", headers={"Authorization": f"Bearer {token}"}
    ) as ac:
        resp = await ac.get("/api/v1/jobs", params={"fit_bucket": "strong"})
        assert resp.status_code == 200
        body = resp.json()
        assert body["total"] == 1
        assert body["items"][0]["title"] == "Strong Fit Role"
    app.dependency_overrides.clear()
