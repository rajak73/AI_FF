from fastapi import APIRouter, Depends, HTTPException, Query, status
from fastapi.responses import PlainTextResponse
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.deps import get_current_user, get_db
from app.models.notification import Notification
from app.models.user import User
from app.schemas.alerts import (
    AlertPreferencesIn,
    AlertPreferencesOut,
    NotificationListOut,
    NotificationOut,
)
from app.services.alerts import service as alerts_service

router = APIRouter(prefix="/alerts", tags=["alerts"])


@router.get("/preferences", response_model=AlertPreferencesOut)
async def get_preferences(
    user: User = Depends(get_current_user), db: AsyncSession = Depends(get_db)
) -> AlertPreferencesOut:
    """US-6.3: row is auto-created with defaults (daily, email-only) on
    first read.
    """
    pref = await alerts_service.get_or_create_preferences(db, user.id)
    return AlertPreferencesOut.model_validate(pref)


@router.put("/preferences", response_model=AlertPreferencesOut)
async def put_preferences(
    body: AlertPreferencesIn,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> AlertPreferencesOut:
    pref = await alerts_service.update_preferences(
        db, user.id, body.frequency, body.channels.model_dump()
    )
    return AlertPreferencesOut.model_validate(pref)


@router.get("/unsubscribe", response_class=PlainTextResponse)
async def unsubscribe(token: str, db: AsyncSession = Depends(get_db)) -> PlainTextResponse:
    """One-tap unsubscribe from an email link (AC3) — deliberately no auth,
    the token is the credential. Honoured immediately: frequency=off.
    """
    pref = await alerts_service.unsubscribe_by_token(db, token)
    if pref is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Unknown unsubscribe token.")
    return PlainTextResponse("You are unsubscribed.")


@router.get("/notifications", response_model=NotificationListOut)
async def list_notifications(
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
    limit: int = Query(default=20, le=100),
    offset: int = Query(default=0, ge=0),
) -> NotificationListOut:
    count_result = await db.execute(
        select(func.count()).select_from(Notification).where(Notification.user_id == user.id)
    )
    total = count_result.scalar_one()

    rows = await db.execute(
        select(Notification)
        .where(Notification.user_id == user.id)
        .order_by(Notification.created_at.desc())
        .limit(limit)
        .offset(offset)
    )
    items = [NotificationOut.model_validate(n) for n in rows.scalars().all()]
    return NotificationListOut(items=items, total=total)
