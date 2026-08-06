import uuid
from datetime import UTC, datetime

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.deps import get_current_user, get_db
from app.models.job import Job, JobStatus
from app.models.match import Match, MatchBucket
from app.models.saved_job import SavedJob
from app.models.user import User
from app.schemas.job import JobOut
from app.schemas.match import FeedItemOut, FeedOut, MatchOut, SavedJobOut

router = APIRouter(tags=["matches"])

BUCKET_RANK = {
    MatchBucket.strong: 0,
    MatchBucket.good: 1,
    MatchBucket.stretch: 2,
    MatchBucket.weak: 3,
}


@router.get("/feed", response_model=FeedOut)
async def get_feed(
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
    bucket: MatchBucket | None = None,
    limit: int = Query(default=20, le=100),
    offset: int = Query(default=0, ge=0),
) -> FeedOut:
    """US-6.1: fit-score-and-recency-blended feed with a "new since your
    last visit" marker. Matches are pre-computed by the RQ worker — this
    endpoint only reads `matches`, never scores inline.
    """
    conditions = [Match.user_id == user.id, Job.status == JobStatus.live]
    if bucket is not None:
        conditions.append(Match.bucket == bucket)

    count_result = await db.execute(
        select(Match).join(Job, Job.id == Match.job_id).where(*conditions)
    )
    all_matches = list(count_result.scalars().all())
    total = len(all_matches)

    # Blend of fit + recency: bucket rank first (strong before good before
    # stretch before weak), then score, then how recently the job appeared.
    all_matches.sort(
        key=lambda m: (BUCKET_RANK[m.bucket], -m.score, -m.computed_at.timestamp())
    )
    page = all_matches[offset : offset + limit]

    job_ids = [m.job_id for m in page]
    jobs_result = await db.execute(select(Job).where(Job.id.in_(job_ids)))
    jobs_by_id = {j.id: j for j in jobs_result.scalars().all()}

    saved_result = await db.execute(
        select(SavedJob.job_id).where(SavedJob.user_id == user.id, SavedJob.job_id.in_(job_ids))
    )
    saved_job_ids = {row[0] for row in saved_result.all()}

    previous_visit = user.last_active_at

    items = []
    for match in page:
        job = jobs_by_id.get(match.job_id)
        if job is None:
            continue
        is_new = bool(previous_visit and job.first_seen_at > previous_visit)
        items.append(
            FeedItemOut(
                job=JobOut.model_validate(job),
                match=MatchOut.model_validate(match),
                is_new=is_new,
                is_saved=match.job_id in saved_job_ids,
            )
        )

    user.last_active_at = datetime.now(UTC)
    await db.commit()

    return FeedOut(items=items, total=total)


@router.get("/jobs/{job_id}/match", response_model=MatchOut)
async def get_job_match(
    job_id: uuid.UUID, user: User = Depends(get_current_user), db: AsyncSession = Depends(get_db)
) -> MatchOut:
    """US-5.2: the full explanation panel for one job — matched/missing
    skills, eligibility flags, preference alignment notes.
    """
    result = await db.execute(
        select(Match).where(Match.user_id == user.id, Match.job_id == job_id)
    )
    match = result.scalar_one_or_none()
    if match is None:
        raise HTTPException(
            status.HTTP_404_NOT_FOUND,
            "No match computed yet for this job — matches are computed shortly after profile "
            "changes; check back in a moment.",
        )
    return MatchOut.model_validate(match)


@router.post("/jobs/{job_id}/save", status_code=status.HTTP_204_NO_CONTENT)
async def save_job(
    job_id: uuid.UUID, user: User = Depends(get_current_user), db: AsyncSession = Depends(get_db)
) -> None:
    result = await db.execute(select(Job).where(Job.id == job_id))
    if result.scalar_one_or_none() is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Job not found.")

    existing = await db.execute(
        select(SavedJob).where(SavedJob.user_id == user.id, SavedJob.job_id == job_id)
    )
    if existing.scalar_one_or_none() is None:
        db.add(SavedJob(user_id=user.id, job_id=job_id))
        await db.commit()


@router.delete("/jobs/{job_id}/save", status_code=status.HTTP_204_NO_CONTENT)
async def unsave_job(
    job_id: uuid.UUID, user: User = Depends(get_current_user), db: AsyncSession = Depends(get_db)
) -> None:
    result = await db.execute(
        select(SavedJob).where(SavedJob.user_id == user.id, SavedJob.job_id == job_id)
    )
    saved = result.scalar_one_or_none()
    if saved is not None:
        await db.delete(saved)
        await db.commit()


@router.get("/saved-jobs", response_model=list[SavedJobOut])
async def list_saved_jobs(
    user: User = Depends(get_current_user), db: AsyncSession = Depends(get_db)
) -> list[SavedJobOut]:
    result = await db.execute(
        select(SavedJob, Job)
        .join(Job, Job.id == SavedJob.job_id)
        .where(SavedJob.user_id == user.id)
        .order_by(SavedJob.created_at.desc())
    )
    return [
        SavedJobOut(job=JobOut.model_validate(job), saved_at=saved.created_at)
        for saved, job in result.all()
    ]
