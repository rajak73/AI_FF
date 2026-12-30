"""Idempotent local/dev seed: starter skill taxonomy + candidate Greenhouse
sources. Run with `python -m app.db.seed`.
"""

import asyncio

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.seed_data import GREENHOUSE_COMPANY_CANDIDATES, STARTER_SKILLS
from app.db.session import async_session_factory
from app.models.skill import Skill, SkillStatus
from app.models.source import Source, SourceStatus, SourceType


async def seed_skills(db: AsyncSession) -> int:
    result = await db.execute(select(Skill.canonical_name))
    existing = {name for (name,) in result.all()}

    created = 0
    for entry in STARTER_SKILLS:
        if entry["canonical_name"] in existing:
            continue
        db.add(
            Skill(
                canonical_name=entry["canonical_name"],
                aliases=entry["aliases"],
                match_case=entry.get("match_case", False),
                domain=entry["domain"],
                status=SkillStatus.canonical,
            )
        )
        created += 1
    return created


async def seed_sources(db: AsyncSession) -> int:
    result = await db.execute(select(Source.name))
    existing = {name for (name,) in result.all()}

    created = 0
    for token in GREENHOUSE_COMPANY_CANDIDATES:
        name = f"greenhouse:{token}"
        if name in existing:
            continue
        db.add(
            Source(
                name=name,
                type=SourceType.greenhouse,
                config={"company_token": token},
                schedule="daily",
                status=SourceStatus.enabled,
            )
        )
        created += 1
    return created


async def main() -> None:
    async with async_session_factory() as db:
        skills_created = await seed_skills(db)
        sources_created = await seed_sources(db)
        await db.commit()
        print(f"Seeded {skills_created} skills, {sources_created} sources.")


if __name__ == "__main__":
    asyncio.run(main())
