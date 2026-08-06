"""Alert preferences, notification send path, digests and deadline
reminders (US-6.3 / US-6.4).

Design notes:
- Preference rows are auto-created with defaults (daily, email-only) on
  first read/write — callers never handle a missing row.
- `create_and_send` is the single write path for notifications: it inserts
  the row (tolerating the partial-unique-index dedupe on job-scoped kinds
  via a SAVEPOINT + IntegrityError catch), sends through the channel
  implementation and marks the row sent/failed.
- Digests cover strong/good matches computed since the user's last digest
  notification (any channel); first digest covers everything.
"""

from __future__ import annotations

import secrets
import uuid
from datetime import UTC, datetime, timedelta

from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.core import storage
from app.models.alert_preference import AlertFrequency, AlertPreference
from app.models.identity import Identity
from app.models.job import Job, JobStatus
from app.models.match import Match, MatchBucket
from app.models.notification import (
    Notification,
    NotificationKind,
    NotificationStatus,
)
from app.models.notification import (
    NotificationChannel as ChannelKind,
)
from app.models.saved_job import SavedJob
from app.models.user import User, UserStatus
from app.services.alerts import channels as channel_impls

DEFAULT_CHANNELS = {"email": True, "push": False, "whatsapp": False}


# --- Preferences -----------------------------------------------------------


async def get_or_create_preferences(db: AsyncSession, user_id: uuid.UUID) -> AlertPreference:
    result = await db.execute(select(AlertPreference).where(AlertPreference.user_id == user_id))
    pref = result.scalar_one_or_none()
    if pref is not None:
        return pref

    pref = AlertPreference(
        user_id=user_id,
        frequency=AlertFrequency.daily,
        channels=dict(DEFAULT_CHANNELS),
        unsubscribe_token=secrets.token_urlsafe(32),
    )
    db.add(pref)
    try:
        await db.commit()
    except IntegrityError:
        # Concurrent first-read created it — use theirs.
        await db.rollback()
        result = await db.execute(
            select(AlertPreference).where(AlertPreference.user_id == user_id)
        )
        return result.scalar_one()
    return pref


async def update_preferences(
    db: AsyncSession, user_id: uuid.UUID, frequency: AlertFrequency, channels: dict
) -> AlertPreference:
    pref = await get_or_create_preferences(db, user_id)
    pref.frequency = frequency
    pref.channels = {name: bool(channels.get(name, False)) for name in DEFAULT_CHANNELS}
    await db.commit()
    return pref


async def unsubscribe_by_token(db: AsyncSession, token: str) -> AlertPreference | None:
    """One-tap unsubscribe from email (AC3) — the token is the credential.
    Returns None for an unknown token.
    """
    result = await db.execute(
        select(AlertPreference).where(AlertPreference.unsubscribe_token == token)
    )
    pref = result.scalar_one_or_none()
    if pref is None:
        return None
    pref.frequency = AlertFrequency.off
    await db.commit()
    return pref


def enabled_channels(pref: AlertPreference) -> list[ChannelKind]:
    toggles = pref.channels or {}
    return [kind for kind in ChannelKind if toggles.get(kind.value) is True]


# --- Notification send path ------------------------------------------------


async def create_and_send(
    db: AsyncSession,
    user: User,
    kind: NotificationKind,
    channel: ChannelKind,
    payload: dict,
    job_id: uuid.UUID | None = None,
) -> Notification | None:
    """Insert a Notification, send it via the channel, mark sent/failed.

    Job-scoped kinds are deduped by the partial unique index
    (user_id, kind, job_id, channel) — a duplicate insert rolls back to the
    SAVEPOINT and returns None (nothing sent, nothing else lost).
    """
    notification = Notification(
        user_id=user.id,
        kind=kind,
        channel=channel,
        payload=payload,
        job_id=job_id,
        status=NotificationStatus.queued,
    )
    try:
        async with db.begin_nested():
            db.add(notification)
            await db.flush()
    except IntegrityError:
        return None

    sent_ok = channel_impls.get_channel(channel).send(user, notification)
    if sent_ok:
        notification.status = NotificationStatus.sent
        notification.sent_at = datetime.now(UTC)
    else:
        notification.status = NotificationStatus.failed
    await db.commit()
    return notification


# --- Instant alerts (strong-fit only, AC1) ---------------------------------


async def send_instant_alerts(
    db: AsyncSession, user_id: uuid.UUID, job_ids: list[uuid.UUID]
) -> int:
    """Sends strong-match notifications for the given jobs — ONLY when the
    user's frequency is `instant`, per enabled channel. Returns notifications
    created (dedupe skips excluded).
    """
    user = await db.get(User, user_id)
    if user is None or user.status != UserStatus.active:
        return 0

    pref = await get_or_create_preferences(db, user_id)
    if pref.frequency != AlertFrequency.instant:
        return 0
    targets = enabled_channels(pref)
    if not targets:
        return 0

    jobs_result = await db.execute(
        select(Job).where(Job.id.in_(job_ids), Job.status == JobStatus.live)
    )
    created = 0
    for job in jobs_result.scalars().all():
        payload = {"job_id": str(job.id), "job_title": job.title}
        for channel in targets:
            notification = await create_and_send(
                db, user, NotificationKind.strong_match, channel, payload, job_id=job.id
            )
            if notification is not None:
                created += 1
    return created


# --- Digests ---------------------------------------------------------------


async def build_digest_payload(db: AsyncSession, user_id: uuid.UUID) -> dict | None:
    """Strong/good matches computed since this user's last digest
    notification (any channel). Returns None when there is nothing to say —
    callers skip the send entirely (no empty digests).
    """
    last_result = await db.execute(
        select(func.max(Notification.created_at)).where(
            Notification.user_id == user_id, Notification.kind == NotificationKind.digest
        )
    )
    since = last_result.scalar()

    conditions = [
        Match.user_id == user_id,
        Match.bucket.in_([MatchBucket.strong, MatchBucket.good]),
        Job.status == JobStatus.live,
    ]
    if since is not None:
        conditions.append(Match.computed_at > since)

    rows = await db.execute(
        select(Match, Job)
        .join(Job, Job.id == Match.job_id)
        .where(*conditions)
        .order_by(Match.score.desc())
    )

    strong: list[dict] = []
    good: list[dict] = []
    for match, job in rows.all():
        item = {"job_id": str(job.id), "job_title": job.title, "score": match.score}
        (strong if match.bucket == MatchBucket.strong else good).append(item)

    if not strong and not good:
        return None

    return {
        "strong": strong,
        "good": good,
        "strong_count": len(strong),
        "good_count": len(good),
        "since": since.isoformat() if since is not None else None,
    }


async def send_digests(db: AsyncSession, frequency: AlertFrequency) -> int:
    """One digest notification per enabled channel for every active user on
    the given frequency, covering the since-last-digest window. Returns the
    number of notifications created.
    """
    users_result = await db.execute(
        select(User, AlertPreference)
        .join(AlertPreference, AlertPreference.user_id == User.id)
        .where(AlertPreference.frequency == frequency, User.status == UserStatus.active)
    )

    created = 0
    for user, pref in users_result.all():
        targets = enabled_channels(pref)
        if not targets:
            continue
        payload = await build_digest_payload(db, user.id)
        if payload is None:
            continue
        for channel in targets:
            notification = await create_and_send(
                db, user, NotificationKind.digest, channel, payload
            )
            if notification is not None:
                created += 1
    return created


# --- Deadline reminders (US-6.4) -------------------------------------------


async def send_deadline_reminders(db: AsyncSession) -> int:
    """Saved jobs whose deadline is exactly 3 days (deadline_t3) or 1 day
    (deadline_t1) away — one notification per enabled channel, deduped by the
    partial unique index so re-runs insert nothing. Returns notifications
    created this run.
    """
    today = datetime.now(UTC).date()
    windows = [
        (today + timedelta(days=3), NotificationKind.deadline_t3),
        (today + timedelta(days=1), NotificationKind.deadline_t1),
    ]

    created = 0
    for target_date, kind in windows:
        rows = await db.execute(
            select(SavedJob.user_id, Job)
            .join(Job, Job.id == SavedJob.job_id)
            .where(Job.status == JobStatus.live, Job.deadline == target_date)
        )
        for user_id, job in rows.all():
            user = await db.get(User, user_id)
            if user is None or user.status != UserStatus.active:
                continue
            pref = await get_or_create_preferences(db, user_id)
            # Unsubscribe/off is honoured immediately (AC3) — reminders too.
            if pref.frequency == AlertFrequency.off:
                continue
            payload = {
                "job_id": str(job.id),
                "job_title": job.title,
                "deadline": job.deadline.isoformat() if job.deadline else None,
            }
            for channel in enabled_channels(pref):
                notification = await create_and_send(
                    db, user, kind, channel, payload, job_id=job.id
                )
                if notification is not None:
                    created += 1
    return created


# --- Selfie retention purge (US-2.2 AC4) -----------------------------------


async def purge_expired_selfies(db: AsyncSession) -> int:
    """Deletes selfie files past their retention window and nulls the ref.
    The face embedding is deliberately retained (US-2.2 AC4 — it keeps the
    duplicate-face guard working after the raw image is gone). Returns the
    number of identities purged.
    """
    now = datetime.now(UTC)
    result = await db.execute(
        select(Identity).where(
            Identity.selfie_retention_expires_at < now,
            Identity.selfie_ref.is_not(None),
        )
    )
    purged = 0
    for identity in result.scalars().all():
        if identity.selfie_ref is not None:
            storage.delete_file_by_ref(identity.selfie_ref)
        identity.selfie_ref = None
        identity.selfie_retention_expires_at = None
        purged += 1
    await db.commit()
    return purged
