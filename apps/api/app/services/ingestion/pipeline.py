from __future__ import annotations

from datetime import UTC, datetime, timedelta

import httpx
from sqlalchemy import delete, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.job import Job, JobStatus
from app.models.job_eligibility import JobEligibility
from app.models.job_skill import JobSkill, RequirementConfidence, RequirementType
from app.models.job_source import JobSource
from app.models.source import Source, SourceHealth, SourceStatus
from app.services.ingestion.base import Connector
from app.services.ingestion.dedupe import find_duplicate_job, get_or_create_company
from app.services.ingestion.greenhouse import GreenhouseConnector
from app.services.ingestion.normalizer import normalise_raw_job

EXPIRY_GRACE = timedelta(hours=24)


async def _find_job_via_same_source(
    db: AsyncSession, source: Source, external_id: str
) -> Job | None:
    """Idempotent re-fetch identity: this exact (source, external_id) pair
    was seen before, so it is definitionally the same job — no fuzzy
    matching involved, and therefore nothing for normalizer/text drift
    between fetches to break.
    """
    result = await db.execute(
        select(Job)
        .join(JobSource, JobSource.job_id == Job.id)
        .where(JobSource.source_id == source.id, JobSource.external_id == external_id)
    )
    return result.scalars().unique().one_or_none()


async def _upsert_job(db: AsyncSession, source: Source, normalised, now: datetime) -> Job:
    company = await get_or_create_company(
        db, normalised.company_name, normalised.normalised_company_name
    )

    existing = await _find_job_via_same_source(db, source, normalised.external_id)
    if existing is None:
        # First time seeing this external_id from this source — only now is
        # fuzzy cross-source matching appropriate (US-4.3: the same real
        # vacancy posted via a different source, e.g. a company career page
        # mirroring its own Greenhouse board).
        existing = await find_duplicate_job(
            db,
            company.id,
            normalised.normalised_title,
            normalised.location,
            normalised.description_raw,
        )

    if existing is None:
        job = Job(
            company_id=company.id,
            title=normalised.title,
            normalised_title=normalised.normalised_title,
            description_raw=normalised.description_raw,
            responsibilities=normalised.responsibilities,
            location=normalised.location,
            remote_type=normalised.remote_type,
            job_type=normalised.job_type,
            experience_min=normalised.experience_min,
            experience_max=normalised.experience_max,
            apply_url=normalised.apply_url,
            apply_method="external_link",
            status=JobStatus.live,
            first_seen_at=now,
            last_seen_at=now,
        )
        db.add(job)
        await db.flush()
    else:
        job = existing
        job.last_seen_at = now
        job.status = JobStatus.live
        job.description_raw = normalised.description_raw
        job.responsibilities = normalised.responsibilities
        # These are all inferred, not human-edited, so a re-fetch should
        # overwrite them — otherwise a normalizer fix never reaches
        # already-ingested jobs on subsequent runs.
        job.remote_type = normalised.remote_type
        job.job_type = normalised.job_type
        job.experience_min = normalised.experience_min
        job.experience_max = normalised.experience_max

    # Skills/eligibility are re-derived from the current description on
    # every fetch (same reasoning as the fields above) — delete-and-recreate
    # rather than diff, since these are small per-job sets.
    await db.execute(delete(JobSkill).where(JobSkill.job_id == job.id))
    for skill in normalised.matched_skills:
        db.add(
            JobSkill(
                job_id=job.id,
                skill_id=skill.id,
                requirement_type=RequirementType.preferred,
                requirement_confidence=RequirementConfidence.low,
            )
        )

    await db.execute(delete(JobEligibility).where(JobEligibility.job_id == job.id))
    for rule in normalised.eligibility_rules:
        db.add(
            JobEligibility(
                job_id=job.id,
                rule_type=rule.rule_type,
                rule_value=rule.rule_value,
                is_hard=rule.is_hard,
            )
        )

    job_source_result = await db.execute(
        select(JobSource).where(
            JobSource.source_id == source.id, JobSource.external_id == normalised.external_id
        )
    )
    job_source = job_source_result.scalar_one_or_none()
    if job_source is None:
        db.add(
            JobSource(
                job_id=job.id,
                source_id=source.id,
                external_id=normalised.external_id,
                source_url=normalised.apply_url,
                fetched_at=now,
                is_primary=True,
            )
        )
    else:
        job_source.fetched_at = now
        job_source.job_id = job.id

    return job


async def _expire_stale_jobs(db: AsyncSession, source: Source, now: datetime) -> int:
    """US-4.4 AC1: a job missing from the source's latest fetch (its
    `last_seen_at` wasn't touched this run) or past its own deadline is
    expired, with a grace window so a single transient fetch hiccup doesn't
    wrongly expire a still-live job.
    """
    cutoff = now - EXPIRY_GRACE
    result = await db.execute(
        select(Job)
        .join(JobSource, JobSource.job_id == Job.id)
        .where(
            JobSource.source_id == source.id,
            Job.status == JobStatus.live,
            Job.last_seen_at < cutoff,
        )
    )
    stale_jobs = list(result.scalars().unique().all())
    for job in stale_jobs:
        job.status = JobStatus.expired
    return len(stale_jobs)


def build_connector(source: Source) -> Connector:
    if source.type.value == "greenhouse":
        return GreenhouseConnector(company_token=source.config["company_token"])
    raise ValueError(f"No connector implemented for source type: {source.type}")


async def run_source(db: AsyncSession, source: Source) -> dict:
    """Fetch -> normalise -> dedupe/upsert -> expire-missing, then record
    the source's health (US-4.1 AC3: 3 consecutive failures raises an
    admin alert — surfaced here via `consecutive_failures`/`health`, the
    admin router exposes it).
    """
    now = datetime.now(UTC)
    connector = build_connector(source)

    try:
        raw_jobs = await connector.fetch()
    except (httpx.HTTPError, KeyError, ValueError) as exc:
        source.consecutive_failures += 1
        source.last_error = str(exc)
        source.health = (
            SourceHealth.failing if source.consecutive_failures >= 3 else SourceHealth.degraded
        )
        source.last_run_at = now
        await db.commit()
        return {"status": "error", "error": str(exc)}

    upserted = 0
    for raw in raw_jobs:
        normalised = await normalise_raw_job(db, raw)
        await _upsert_job(db, source, normalised, now)
        upserted += 1

    expired = await _expire_stale_jobs(db, source, now)

    source.consecutive_failures = 0
    source.health = SourceHealth.healthy
    source.last_error = None
    source.last_run_at = now
    await db.commit()

    return {"status": "ok", "fetched": len(raw_jobs), "upserted": upserted, "expired": expired}


async def run_all_enabled_sources(db: AsyncSession) -> list[dict]:
    result = await db.execute(select(Source).where(Source.status == SourceStatus.enabled))
    sources = list(result.scalars().all())
    return [await run_source(db, source) for source in sources]
