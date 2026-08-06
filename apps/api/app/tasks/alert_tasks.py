"""RQ task functions for alerts (US-6.3/6.4) and selfie retention purge
(US-2.2 AC4). Mirrors `app.tasks.matching_tasks`: RQ workers call these as
plain sync functions (referenced by import path when enqueued), so each
wraps `asyncio.run()` around the actual async DB work — this module is
imported fresh in the worker process, so a new event loop per job is
correct and doesn't collide with the API process's own loop.

The digest/reminder/purge jobs are driven by app/scheduler.py (`python -m
app.scheduler`, the `scheduler` service in docker-compose.yml), which
enqueues each of them onto the alerts queue on its own interval (daily,
weekly, daily, daily respectively — see app/scheduler.py for exact timing,
including which jobs run immediately on startup). For a one-off manual run
outside that schedule:
    docker compose run worker python -m app.tasks.alert_tasks daily
    docker compose run worker python -m app.tasks.alert_tasks weekly
    docker compose run worker python -m app.tasks.alert_tasks reminders
    docker compose run worker python -m app.tasks.alert_tasks purge_selfies
"""

from __future__ import annotations

import asyncio
import sys
import uuid

from app.db.session import async_session_factory
from app.models.alert_preference import AlertFrequency
from app.services.alerts import service as alerts_service


async def _send_instant_alerts_async(user_id: str, job_ids: list[str]) -> int:
    async with async_session_factory() as db:
        return await alerts_service.send_instant_alerts(
            db, uuid.UUID(user_id), [uuid.UUID(job_id) for job_id in job_ids]
        )


def send_instant_alerts(user_id: str, job_ids: list[str]) -> int:
    """Enqueued by the matching fanout (via app.core.queue) after new
    strong-bucket matches are written. Only sends when the user's alert
    frequency is `instant` (AC1: instant = strong-fit only).
    """
    return asyncio.run(_send_instant_alerts_async(user_id, job_ids))


async def _send_digests_async(frequency: AlertFrequency) -> dict:
    async with async_session_factory() as db:
        created = await alerts_service.send_digests(db, frequency)
    return {"frequency": frequency.value, "notifications_created": created}


def send_daily_digest() -> dict:
    return asyncio.run(_send_digests_async(AlertFrequency.daily))


def send_weekly_digest() -> dict:
    return asyncio.run(_send_digests_async(AlertFrequency.weekly))


async def _send_deadline_reminders_async() -> dict:
    async with async_session_factory() as db:
        created = await alerts_service.send_deadline_reminders(db)
    return {"notifications_created": created}


def send_deadline_reminders() -> dict:
    return asyncio.run(_send_deadline_reminders_async())


async def _purge_expired_selfies_async() -> dict:
    async with async_session_factory() as db:
        purged = await alerts_service.purge_expired_selfies(db)
    return {"selfies_purged": purged}


def purge_expired_selfies() -> dict:
    return asyncio.run(_purge_expired_selfies_async())


_DISPATCH = {
    "daily": send_daily_digest,
    "weekly": send_weekly_digest,
    "reminders": send_deadline_reminders,
    "purge_selfies": purge_expired_selfies,
}

if __name__ == "__main__":
    if len(sys.argv) > 1 and sys.argv[1] in _DISPATCH:
        print(_DISPATCH[sys.argv[1]]())
    else:
        print("Usage: python -m app.tasks.alert_tasks {daily|weekly|reminders|purge_selfies}")
