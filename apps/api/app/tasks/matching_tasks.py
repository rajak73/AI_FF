"""RQ task functions for match computation (BRD §9.2: recompute on profile
change, on new job ingest, and nightly). RQ workers call these as plain sync
functions (referenced by import path when enqueued), so each wraps an
`asyncio.run()` around the actual async DB work — this module is imported
fresh in the worker process, so a new event loop per job is correct and
doesn't collide with the API process's own loop.

Nightly recompute is driven by app/scheduler.py (`python -m app.scheduler`,
the `scheduler` service in docker-compose.yml), which enqueues
recompute_all_matches onto the matching queue once every 24h via
app.core.queue.enqueue_recompute_all_matches. For a one-off manual run
outside that schedule:
    docker compose run worker python -m app.tasks.matching_tasks recompute_all
"""

from __future__ import annotations

import asyncio
import sys
import uuid

from sqlalchemy import select

from app.db.session import async_session_factory
from app.models.user import User, UserStatus
from app.services.matching_service import compute_and_store_matches_for_user


async def _compute_matches_for_user_async(user_id: str) -> int:
    async with async_session_factory() as db:
        result = await compute_and_store_matches_for_user(db, uuid.UUID(user_id))

    # Post-commit fanout (P3 US-6.3): newly-strong matches go to the alerts
    # queue for instant delivery. The frequency==instant gate lives in the
    # alerts service, so enqueueing unconditionally per user is correct.
    new_strong_job_ids = result["new_strong_job_ids"]
    if new_strong_job_ids:
        from app.core.queue import enqueue_send_instant_alerts

        enqueue_send_instant_alerts(user_id, [str(job_id) for job_id in new_strong_job_ids])

    return result["count"]


def compute_matches_for_user(user_id: str) -> int:
    return asyncio.run(_compute_matches_for_user_async(user_id))


async def _recompute_all_matches_async() -> dict:
    async with async_session_factory() as db:
        result = await db.execute(select(User.id).where(User.status == UserStatus.active))
        user_ids = [row[0] for row in result.all()]

    total_matches = 0
    for user_id in user_ids:
        total_matches += await _compute_matches_for_user_async(str(user_id))

    return {"users_processed": len(user_ids), "matches_written": total_matches}


def recompute_all_matches() -> dict:
    return asyncio.run(_recompute_all_matches_async())


if __name__ == "__main__":
    if len(sys.argv) > 1 and sys.argv[1] == "recompute_all":
        print(recompute_all_matches())
    else:
        print("Usage: python -m app.tasks.matching_tasks recompute_all")
