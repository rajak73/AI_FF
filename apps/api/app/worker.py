"""Entry point for the RQ worker: `python -m app.worker`.
Listens on both the matching and alerts queues. Uses the same
settings-driven Redis connection as the rest of the app (app.core.queue)
rather than relying on the `rq` CLI's own env var/flag handling, so dev
and docker-compose configs stay in one place.
"""

from rq import Worker

from app.core.queue import (
    ALERTS_QUEUE_NAME,
    MATCHING_QUEUE_NAME,
    get_alerts_queue,
    get_matching_queue,
    get_sync_redis,
)

if __name__ == "__main__":
    worker = Worker([get_matching_queue(), get_alerts_queue()], connection=get_sync_redis())
    print(f"Starting RQ worker for queues '{MATCHING_QUEUE_NAME}', '{ALERTS_QUEUE_NAME}'...")
    worker.work()
