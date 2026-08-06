from datetime import UTC, datetime

from sqlalchemy import select

from app.models.job import Job, JobStatus, JobType, RemoteType
from app.models.job_skill import JobSkill, RequirementType
from app.models.match import Match
from app.models.profile import Profile
from app.models.skill import Skill, SkillStatus
from app.models.user import User
from app.models.user_skill import UserSkill
from app.services.ingestion.dedupe import get_or_create_company
from app.services.matching_service import compute_and_store_matches_for_user


async def _make_user_with_profile(db_session, total_experience_years=2):
    user = User(phone_number="+919812355555", phone_verified=True)
    db_session.add(user)
    await db_session.flush()
    profile = Profile(user_id=user.id, total_experience_years=total_experience_years, education=[{"degree": "B.Tech"}])
    db_session.add(profile)
    await db_session.flush()
    return user


async def _make_job(db_session, title="Backend Engineer"):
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


async def test_compute_and_store_matches_creates_match_rows(db_session):
    user = await _make_user_with_profile(db_session)

    python = Skill(canonical_name="Python", aliases=[], status=SkillStatus.canonical)
    db_session.add(python)
    await db_session.flush()
    db_session.add(UserSkill(user_id=user.id, skill_id=python.id))
    await db_session.flush()

    job = await _make_job(db_session)
    db_session.add(
        JobSkill(job_id=job.id, skill_id=python.id, requirement_type=RequirementType.preferred)
    )
    await db_session.commit()

    written = await compute_and_store_matches_for_user(db_session, user.id)
    assert written["count"] == 1

    result = await db_session.execute(select(Match).where(Match.user_id == user.id))
    matches = result.scalars().all()
    assert len(matches) == 1
    assert matches[0].job_id == job.id
    assert matches[0].score > 0
    # Full preferred-skill coverage (weight-shifted: <3 required skills)
    # scores strong, and a brand-new strong row is reported for fanout.
    assert written["new_strong_job_ids"] == [job.id]


async def test_compute_and_store_matches_reports_newly_strong_jobs_once(db_session):
    user = await _make_user_with_profile(db_session)

    skills = []
    for name in ("Python", "SQL", "Docker"):
        skill = Skill(canonical_name=name, aliases=[], status=SkillStatus.canonical)
        db_session.add(skill)
        skills.append(skill)
    await db_session.flush()
    for skill in skills:
        db_session.add(UserSkill(user_id=user.id, skill_id=skill.id))

    job = await _make_job(db_session)
    for skill in skills:
        db_session.add(
            JobSkill(job_id=job.id, skill_id=skill.id, requirement_type=RequirementType.required)
        )
    await db_session.commit()

    # Full required-skill coverage -> strong bucket -> reported as newly strong.
    first = await compute_and_store_matches_for_user(db_session, user.id)
    assert first["new_strong_job_ids"] == [job.id]

    # Second run: still strong, but not NEWLY strong — no repeat fanout.
    second = await compute_and_store_matches_for_user(db_session, user.id)
    assert second["new_strong_job_ids"] == []


async def test_compute_and_store_matches_updates_existing_row_not_duplicates(db_session):
    user = await _make_user_with_profile(db_session)
    await _make_job(db_session)
    await db_session.commit()

    await compute_and_store_matches_for_user(db_session, user.id)
    await compute_and_store_matches_for_user(db_session, user.id)

    result = await db_session.execute(select(Match).where(Match.user_id == user.id))
    assert len(result.scalars().all()) == 1


async def test_compute_and_store_matches_ignores_non_live_jobs(db_session):
    user = await _make_user_with_profile(db_session)
    job = await _make_job(db_session)
    job.status = JobStatus.expired
    await db_session.commit()

    written = await compute_and_store_matches_for_user(db_session, user.id)
    assert written["count"] == 0
