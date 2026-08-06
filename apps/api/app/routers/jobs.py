import uuid

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.deps import get_current_user_optional, get_db
from app.models.job import Job, JobStatus, JobType
from app.models.match import Match, MatchBucket
from app.models.user import User
from app.schemas.job import JobListOut, JobOut

router = APIRouter(prefix="/jobs", tags=["jobs"])


@router.get("", response_model=JobListOut)
async def list_jobs(
    db: AsyncSession = Depends(get_db),
    user: User | None = Depends(get_current_user_optional),
    keyword: str | None = None,
    location: str | None = None,
    job_type: JobType | None = None,
    fit_bucket: MatchBucket | None = None,
    limit: int = Query(default=20, le=100),
    offset: int = Query(default=0, ge=0),
) -> JobListOut:
    """US-6.2: keyword/location/job-type/fit-bucket filters, recency-sorted.
    `fit_bucket` only applies for an authenticated caller with computed
    matches — the BRD's blended fit+recency feed sort lives at `GET /feed`;
    this stays a plain search endpoint.
    """
    conditions = [Job.status == JobStatus.live]
    if keyword:
        conditions.append(Job.title.ilike(f"%{keyword}%"))
    if location:
        conditions.append(func.array_to_string(Job.location, ",").ilike(f"%{location}%"))
    if job_type:
        conditions.append(Job.job_type == job_type)

    base_query = select(Job).where(*conditions)
    count_query = select(func.count()).select_from(Job).where(*conditions)
    if fit_bucket is not None and user is not None:
        base_query = base_query.join(Match, Match.job_id == Job.id).where(
            Match.user_id == user.id, Match.bucket == fit_bucket
        )
        count_query = (
            select(func.count())
            .select_from(Job)
            .join(Match, Match.job_id == Job.id)
            .where(*conditions, Match.user_id == user.id, Match.bucket == fit_bucket)
        )

    count_result = await db.execute(count_query)
    total = count_result.scalar_one()

    result = await db.execute(
        base_query.order_by(Job.first_seen_at.desc()).limit(limit).offset(offset)
    )
    jobs = list(result.scalars().all())

    return JobListOut(items=[JobOut.model_validate(job) for job in jobs], total=total)


@router.get("/{job_id}", response_model=JobOut)
async def get_job(job_id: uuid.UUID, db: AsyncSession = Depends(get_db)) -> JobOut:
    """Single-job detail (US-6.3 AC2 deep-link target): 404 for an unknown
    job id AND for a job that is no longer live, mirroring the live-only
    filter already applied by `list_jobs`.
    """
    result = await db.execute(select(Job).where(Job.id == job_id))
    job = result.scalar_one_or_none()
    if job is None or job.status != JobStatus.live:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Job not found.")
    return JobOut.model_validate(job)
