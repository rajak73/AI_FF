import uuid

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.deps import get_db, require_admin
from app.core.queue import enqueue_recompute_all_matches
from app.models.job import Job, JobStatus
from app.models.skill import Skill, SkillStatus
from app.models.source import Source
from app.schemas.admin import JobModerationOut, SkillPendingOut, SourceOut, SourceRunOut
from app.services.ingestion.pipeline import run_source

router = APIRouter(prefix="/admin", tags=["admin"], dependencies=[Depends(require_admin)])


@router.get("/sources", response_model=list[SourceOut])
async def list_sources(db: AsyncSession = Depends(get_db)) -> list[Source]:
    result = await db.execute(select(Source))
    return list(result.scalars().all())


@router.post("/sources/{source_id}/run", response_model=SourceRunOut)
async def trigger_source_run(source_id: uuid.UUID, db: AsyncSession = Depends(get_db)) -> SourceRunOut:
    result = await db.execute(select(Source).where(Source.id == source_id))
    source = result.scalar_one_or_none()
    if source is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Source not found.")

    run_result = await run_source(db, source)
    if run_result.get("status") == "ok" and (
        run_result.get("upserted", 0) or run_result.get("expired", 0)
    ):
        enqueue_recompute_all_matches()
    return SourceRunOut(**run_result)


@router.get("/jobs", response_model=list[JobModerationOut])
async def list_jobs_for_moderation(
    status_filter: JobStatus = JobStatus.quarantined, db: AsyncSession = Depends(get_db)
) -> list[Job]:
    result = await db.execute(select(Job).where(Job.status == status_filter))
    return list(result.scalars().all())


@router.get("/skills/pending", response_model=list[SkillPendingOut])
async def list_pending_skills(db: AsyncSession = Depends(get_db)) -> list[Skill]:
    result = await db.execute(select(Skill).where(Skill.status == SkillStatus.pending_review))
    return list(result.scalars().all())


@router.post("/skills/{skill_id}/promote", response_model=SkillPendingOut)
async def promote_skill(skill_id: uuid.UUID, db: AsyncSession = Depends(get_db)) -> Skill:
    result = await db.execute(select(Skill).where(Skill.id == skill_id))
    skill = result.scalar_one_or_none()
    if skill is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Skill not found.")

    skill.status = SkillStatus.canonical
    await db.commit()
    await db.refresh(skill)
    return skill
