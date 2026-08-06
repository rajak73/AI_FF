from functools import lru_cache

import redis
from rq import Queue

from app.core.config import get_settings

MATCHING_QUEUE_NAME = "matching"
ALERTS_QUEUE_NAME = "alerts"


@lru_cache
def get_sync_redis() -> redis.Redis:
    """RQ needs a synchronous redis-py connection — separate from the
    `redis.asyncio` client the rest of the app uses (app.core.redis).
    """
    settings = get_settings()
    return redis.from_url(settings.redis_url)


@lru_cache
def get_matching_queue() -> Queue:
    return Queue(MATCHING_QUEUE_NAME, connection=get_sync_redis())


def enqueue_compute_matches_for_user(user_id: str) -> None:
    from app.tasks.matching_tasks import compute_matches_for_user

    get_matching_queue().enqueue(compute_matches_for_user, user_id)


def enqueue_recompute_all_matches() -> None:
    from app.tasks.matching_tasks import recompute_all_matches

    get_matching_queue().enqueue(recompute_all_matches)


@lru_cache
def get_alerts_queue() -> Queue:
    return Queue(ALERTS_QUEUE_NAME, connection=get_sync_redis())


def enqueue_send_instant_alerts(user_id: str, job_ids: list[str]) -> None:
    from app.tasks.alert_tasks import send_instant_alerts

    get_alerts_queue().enqueue(send_instant_alerts, user_id, job_ids)


def enqueue_send_daily_digest() -> None:
    from app.tasks.alert_tasks import send_daily_digest

    get_alerts_queue().enqueue(send_daily_digest)


def enqueue_send_weekly_digest() -> None:
    from app.tasks.alert_tasks import send_weekly_digest

    get_alerts_queue().enqueue(send_weekly_digest)


def enqueue_send_deadline_reminders() -> None:
    from app.tasks.alert_tasks import send_deadline_reminders

    get_alerts_queue().enqueue(send_deadline_reminders)


def enqueue_purge_expired_selfies() -> None:
    from app.tasks.alert_tasks import purge_expired_selfies

    get_alerts_queue().enqueue(purge_expired_selfies)
