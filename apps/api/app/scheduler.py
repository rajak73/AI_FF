"""Entry point for the periodic-job scheduler: `python -m app.scheduler`.

Fills the gap noted in app.tasks.matching_tasks and app.tasks.alert_tasks:
this build has an RQ worker (app/worker.py) that runs jobs *on demand* (e.g.
after a profile change), but nothing was ever driving the periodic jobs —
nightly match recompute, digest emails, deadline reminders, and the 90-day
selfie-retention purge (BRD US-2.1 AC4, a hard legal requirement) never fired
on their own.

This is intentionally not Celery beat / rq-scheduler — a small, single
long-running process is enough for this project's scale. It wakes up every
`SCHEDULER_TICK_SECONDS` (default 1h), and for each registered job checks
whether its own interval has elapsed since it last ran successfully. Due
jobs are *enqueued* onto the existing RQ queues (via app.core.queue's
enqueue_* helpers) rather than run in-process — this keeps the scheduler
itself free of DB sessions and reuses the same task functions the worker
already executes for on-demand runs.

Last-run timestamps are tracked in memory only (module-level dict), not
persisted — acceptable for a dev-scale fix; a restart resets the clock for
each job (see _JOBS below for which jobs run immediately on startup vs. wait
a full interval).

A job that raises is logged and simply retried on the next tick (up to an
hour later, not a full day/week later) rather than treated as "ran" — for
a legally-mandated purge job in particular, silently waiting a full 24h to
retry a transient failure is worse than checking again in an hour.
"""

from __future__ import annotations

import logging
import time
from collections.abc import Callable

from app.core.config import get_settings
from app.core.queue import (
    enqueue_purge_expired_selfies,
    enqueue_recompute_all_matches,
    enqueue_send_daily_digest,
    enqueue_send_deadline_reminders,
    enqueue_send_weekly_digest,
)

logger = logging.getLogger("scheduler")

DAY_SECONDS = 24 * 60 * 60
WEEK_SECONDS = 7 * DAY_SECONDS

# name -> (enqueue callable, interval seconds, run immediately on startup?)
#
# purge_expired_selfies and send_deadline_reminders run immediately on
# startup: the former is the legal-retention job (no reason to let expired
# selfies sit around for up to a day after a fresh deploy) and the latter is
# cheap and time-sensitive. The digests and nightly recompute wait for their
# first full interval so a container restart during dev doesn't re-spam
# users with digest emails.
_JOBS: tuple[tuple[str, Callable[[], None], int, bool], ...] = (
    ("recompute_all_matches", enqueue_recompute_all_matches, DAY_SECONDS, False),
    ("send_daily_digest", enqueue_send_daily_digest, DAY_SECONDS, False),
    ("send_weekly_digest", enqueue_send_weekly_digest, WEEK_SECONDS, False),
    ("send_deadline_reminders", enqueue_send_deadline_reminders, DAY_SECONDS, True),
    ("purge_expired_selfies", enqueue_purge_expired_selfies, DAY_SECONDS, True),
)


def _init_last_run() -> dict[str, float | None]:
    """None means "never run" -> due immediately on the first tick."""
    now = time.time()
    last_run: dict[str, float | None] = {}
    for name, _fn, _interval, run_on_startup in _JOBS:
        last_run[name] = None if run_on_startup else now
    return last_run


def _due(last_run: dict[str, float | None], name: str, interval: int) -> bool:
    last = last_run[name]
    return last is None or (time.time() - last) >= interval


def run_forever() -> None:
    settings = get_settings()
    last_run = _init_last_run()

    logger.info(
        "scheduler starting, tick=%ss, jobs=%s",
        settings.scheduler_tick_seconds,
        [name for name, *_ in _JOBS],
    )

    while True:
        for name, enqueue_fn, interval, _run_on_startup in _JOBS:
            if not _due(last_run, name, interval):
                continue
            try:
                logger.info("enqueueing due job: %s", name)
                enqueue_fn()
            except Exception:
                logger.exception("failed to enqueue job %s; will retry next tick", name)
            else:
                last_run[name] = time.time()

        time.sleep(settings.scheduler_tick_seconds)


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO, format="%(levelname)s:%(name)s:%(message)s")
    run_forever()
