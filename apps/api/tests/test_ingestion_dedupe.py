from datetime import UTC, datetime

from app.models.job import Job, JobStatus, JobType, RemoteType
from app.services.ingestion.dedupe import find_duplicate_job, get_or_create_company


async def test_get_or_create_company_is_idempotent(db_session):
    company1 = await get_or_create_company(db_session, "Stripe", "stripe")
    company2 = await get_or_create_company(db_session, "Stripe Inc.", "stripe")

    assert company1.id == company2.id


async def _make_job(db_session, company_id, title, normalised_title, location, description):
    now = datetime.now(UTC)
    job = Job(
        company_id=company_id,
        title=title,
        normalised_title=normalised_title,
        description_raw=description,
        location=location,
        remote_type=RemoteType.remote,
        job_type=JobType.full_time,
        status=JobStatus.live,
        first_seen_at=now,
        last_seen_at=now,
    )
    db_session.add(job)
    await db_session.flush()
    return job


async def test_find_duplicate_job_matches_same_company_title_location_and_similar_description(
    db_session,
):
    company = await get_or_create_company(db_session, "Stripe", "stripe")
    existing = await _make_job(
        db_session,
        company.id,
        "Backend Engineer",
        "backend engineer",
        ["Remote"],
        "We are looking for a backend engineer to build payment APIs at scale.",
    )

    duplicate = await find_duplicate_job(
        db_session,
        company.id,
        "backend engineer",
        ["Remote"],
        "We are looking for a backend engineer to build payment APIs at large scale.",
    )

    assert duplicate is not None
    assert duplicate.id == existing.id


async def test_find_duplicate_job_returns_none_for_different_location(db_session):
    company = await get_or_create_company(db_session, "Stripe", "stripe")
    await _make_job(
        db_session,
        company.id,
        "Backend Engineer",
        "backend engineer",
        ["Remote"],
        "We are looking for a backend engineer to build payment APIs at scale.",
    )

    duplicate = await find_duplicate_job(
        db_session,
        company.id,
        "backend engineer",
        ["Bengaluru"],
        "We are looking for a backend engineer to build payment APIs at scale.",
    )

    assert duplicate is None


async def test_find_duplicate_job_returns_none_for_dissimilar_description(db_session):
    company = await get_or_create_company(db_session, "Stripe", "stripe")
    await _make_job(
        db_session,
        company.id,
        "Software Engineer",
        "software engineer",
        ["Remote"],
        "We are looking for a backend engineer to build payment APIs at scale.",
    )

    duplicate = await find_duplicate_job(
        db_session,
        company.id,
        "software engineer",
        ["Remote"],
        "Join our design team to craft delightful user experiences for millions of customers.",
    )

    assert duplicate is None
