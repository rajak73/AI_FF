from datetime import UTC, datetime

from sqlalchemy import select
from sqlalchemy.ext.asyncio import async_sessionmaker

from app.models.job import Job, JobStatus, JobType, RemoteType
from app.models.match import Match
from app.models.profile import Profile
from app.models.user import User, UserStatus
from app.services.ingestion.dedupe import get_or_create_company
from app.tasks import matching_tasks


async def _seed_user_and_job(db_session):
    user = User(phone_number="+919812366666", phone_verified=True)
    db_session.add(user)
    await db_session.flush()
    db_session.add(Profile(user_id=user.id, total_experience_years=1))

    company = await get_or_create_company(db_session, "Acme", "acme")
    now = datetime.now(UTC)
    db_session.add(
        Job(
            company_id=company.id,
            title="Backend Engineer",
            normalised_title="backend engineer",
            description_raw="desc",
            location=["Remote"],
            remote_type=RemoteType.remote,
            job_type=JobType.full_time,
            status=JobStatus.live,
            first_seen_at=now,
            last_seen_at=now,
        )
    )
    await db_session.commit()
    return user


async def test_compute_matches_for_user_task_writes_match_rows(db_engine, db_session, monkeypatch):
    user = await _seed_user_and_job(db_session)

    # Point the task module's session factory at the same test engine the
    # `db_session` fixture uses, rather than the app-wide production engine
    # it imports by default — the task is meant to open its own session
    # (that's correct for a real RQ worker process), we just need it aimed
    # at the test database here.
    test_session_factory = async_sessionmaker(db_engine, expire_on_commit=False)
    monkeypatch.setattr(matching_tasks, "async_session_factory", test_session_factory)

    written = await matching_tasks._compute_matches_for_user_async(str(user.id))
    assert written == 1

    result = await db_session.execute(select(Match).where(Match.user_id == user.id))
    assert len(result.scalars().all()) == 1


async def test_recompute_all_matches_task_processes_all_active_users(db_engine, db_session, monkeypatch):
    user1 = await _seed_user_and_job(db_session)
    user2 = User(phone_number="+919812377777", phone_verified=True)
    db_session.add(user2)
    await db_session.flush()
    db_session.add(Profile(user_id=user2.id))
    await db_session.commit()

    test_session_factory = async_sessionmaker(db_engine, expire_on_commit=False)
    monkeypatch.setattr(matching_tasks, "async_session_factory", test_session_factory)

    result = await matching_tasks._recompute_all_matches_async()
    assert result["users_processed"] == 2

    matches_result = await db_session.execute(select(Match))
    match_user_ids = {m.user_id for m in matches_result.scalars().all()}
    assert user1.id in match_user_ids


async def test_recompute_all_matches_skips_inactive_users(db_engine, db_session, monkeypatch):
    await _seed_user_and_job(db_session)
    inactive_user = User(phone_number="+919812388888", phone_verified=True, status=UserStatus.blocked)
    db_session.add(inactive_user)
    await db_session.flush()
    db_session.add(Profile(user_id=inactive_user.id))
    await db_session.commit()

    test_session_factory = async_sessionmaker(db_engine, expire_on_commit=False)
    monkeypatch.setattr(matching_tasks, "async_session_factory", test_session_factory)

    result = await matching_tasks._recompute_all_matches_async()
    assert result["users_processed"] == 1  # only the active user
