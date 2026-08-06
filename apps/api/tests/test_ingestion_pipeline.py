from datetime import UTC, datetime, timedelta

import respx
from httpx import Response
from sqlalchemy import select

from app.models.job import Job, JobStatus
from app.models.job_source import JobSource
from app.models.source import Source, SourceHealth, SourceStatus, SourceType
from app.services.ingestion.dedupe import get_or_create_company
from app.services.ingestion.pipeline import _expire_stale_jobs, run_source

GREENHOUSE_URL = "https://boards-api.greenhouse.io/v1/boards/acme/jobs"


def _greenhouse_payload(jobs: list[dict]) -> dict:
    return {"jobs": jobs}


def _job_payload(
    job_id: int, title: str, location: str = "Bengaluru, India", content: str | None = None
) -> dict:
    return {
        "id": job_id,
        "title": title,
        "location": {"name": location},
        "content": content or "<p>Own our backend APIs.</p><ul><li>Build things</li></ul>",
        "absolute_url": f"https://boards.greenhouse.io/acme/jobs/{job_id}",
        "departments": [{"name": "Engineering"}],
        "updated_at": "2026-01-01T00:00:00Z",
    }


async def _make_source(db_session) -> Source:
    source = Source(
        name="greenhouse:acme",
        type=SourceType.greenhouse,
        config={"company_token": "acme"},
        status=SourceStatus.enabled,
    )
    db_session.add(source)
    await db_session.flush()
    return source


@respx.mock
async def test_run_source_ingests_jobs_and_marks_source_healthy(db_session):
    respx.get(GREENHOUSE_URL).mock(
        return_value=Response(200, json=_greenhouse_payload([_job_payload(1, "Backend Engineer")]))
    )
    source = await _make_source(db_session)

    result = await run_source(db_session, source)

    assert result["status"] == "ok"
    assert result["upserted"] == 1
    assert source.health == SourceHealth.healthy
    assert source.consecutive_failures == 0

    jobs = (await db_session.execute(select(Job))).scalars().all()
    assert len(jobs) == 1
    assert jobs[0].title == "Backend Engineer"


@respx.mock
async def test_run_source_is_idempotent_on_repeat_fetch(db_session):
    payload = _greenhouse_payload([_job_payload(1, "Backend Engineer")])
    respx.get(GREENHOUSE_URL).mock(return_value=Response(200, json=payload))
    source = await _make_source(db_session)

    await run_source(db_session, source)
    await run_source(db_session, source)

    jobs = (await db_session.execute(select(Job))).scalars().all()
    assert len(jobs) == 1  # second fetch updates the same job, doesn't duplicate it


@respx.mock
async def test_repeat_fetch_with_drastically_different_description_still_updates_not_duplicates(
    db_session,
):
    """Regression test: same-source re-fetch identity must key off the
    connector's external_id, not fuzzy description similarity — a live
    verification run found that a JD-cleaning change (or any real edit to
    the posting) could drop the before/after similarity below the dedupe
    threshold and silently create a duplicate Job on every re-fetch.
    """
    route = respx.get(GREENHOUSE_URL)
    source = await _make_source(db_session)

    route.mock(
        return_value=Response(
            200,
            json=_greenhouse_payload(
                [_job_payload(1, "Backend Engineer", content="<p>Own our backend APIs.</p>")]
            ),
        )
    )
    await run_source(db_session, source)

    route.mock(
        return_value=Response(
            200,
            json=_greenhouse_payload(
                [
                    _job_payload(
                        1,
                        "Backend Engineer",
                        content="<div>Completely rewritten JD text, sharing nothing "
                        "in common with the original posting wording at all.</div>",
                    )
                ]
            ),
        )
    )
    await run_source(db_session, source)

    jobs = (await db_session.execute(select(Job))).scalars().all()
    assert len(jobs) == 1
    assert "Completely rewritten" in jobs[0].description_raw


@respx.mock
async def test_run_source_records_failure_and_degrades_health(db_session):
    respx.get(GREENHOUSE_URL).mock(return_value=Response(500))
    source = await _make_source(db_session)

    result = await run_source(db_session, source)

    assert result["status"] == "error"
    assert source.consecutive_failures == 1
    assert source.health == SourceHealth.degraded


@respx.mock
async def test_run_source_marks_failing_after_three_consecutive_failures(db_session):
    respx.get(GREENHOUSE_URL).mock(return_value=Response(500))
    source = await _make_source(db_session)

    for _ in range(3):
        await run_source(db_session, source)

    assert source.consecutive_failures == 3
    assert source.health == SourceHealth.failing


async def test_expire_stale_jobs_marks_jobs_missing_from_latest_fetch(db_session):
    source = await _make_source(db_session)
    company = await get_or_create_company(db_session, "Acme", "acme")
    now = datetime.now(UTC)
    stale_time = now - timedelta(hours=48)

    job = Job(
        company_id=company.id,
        title="Old Job",
        normalised_title="old job",
        description_raw="desc",
        location=[],
        first_seen_at=stale_time,
        last_seen_at=stale_time,
        status=JobStatus.live,
    )
    db_session.add(job)
    await db_session.flush()
    db_session.add(
        JobSource(
            job_id=job.id,
            source_id=source.id,
            external_id="ext-1",
            source_url="https://example.com",
            fetched_at=stale_time,
        )
    )
    await db_session.flush()

    expired_count = await _expire_stale_jobs(db_session, source, now)
    await db_session.flush()

    await db_session.refresh(job)
    assert expired_count == 1
    assert job.status == JobStatus.expired
