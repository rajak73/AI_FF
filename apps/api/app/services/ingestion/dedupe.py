from __future__ import annotations

import uuid

from rapidfuzz import fuzz
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.company import Company
from app.models.job import Job

DESCRIPTION_SIMILARITY_THRESHOLD = 85


async def get_or_create_company(db: AsyncSession, name: str, normalised_name: str) -> Company:
    result = await db.execute(select(Company).where(Company.normalised_name == normalised_name))
    company = result.scalar_one_or_none()
    if company is None:
        company = Company(name=name, normalised_name=normalised_name)
        db.add(company)
        await db.flush()
    return company


async def find_duplicate_job(
    db: AsyncSession,
    company_id: uuid.UUID,
    normalised_title: str,
    location: list[str],
    description_raw: str,
) -> Job | None:
    """Dedupe key = normalised(company) + normalised(title) + location,
    tie-broken by description similarity (US-4.3 AC1). Candidates share
    company + title + location exactly; the fuzzy pass on description
    guards against two genuinely different roles that happen to share a
    generic title (e.g. "Software Engineer" at two different locations
    listed identically).
    """
    result = await db.execute(
        select(Job).where(
            Job.company_id == company_id,
            Job.normalised_title == normalised_title,
        )
    )
    candidates = list(result.scalars().all())

    for candidate in candidates:
        if candidate.location != location:
            continue
        similarity = fuzz.ratio(candidate.description_raw, description_raw)
        if similarity >= DESCRIPTION_SIMILARITY_THRESHOLD:
            return candidate

    return None
