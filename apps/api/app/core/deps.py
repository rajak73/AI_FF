
from fastapi import Depends, HTTPException, Request, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from redis.asyncio import Redis
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import Settings, get_settings
from app.core.redis import get_redis
from app.core.security import decode_access_token
from app.db.session import get_db
from app.models.user import User, UserStatus

bearer_scheme = HTTPBearer(auto_error=False)


def resolve_client_ip(
    peer_ip: str | None, forwarded_for: str | None, trusted_proxy_hops: int
) -> str:
    """Pick the client address used for rate limits and session anomaly checks.

    X-Forwarded-For is a list that every proxy appends to, so only the last
    `trusted_proxy_hops` entries were written by infrastructure we control;
    anything to the left of that is whatever the client sent. With 0 trusted
    hops the header is ignored entirely and the socket peer address is used.
    """
    peer = peer_ip or "unknown"
    if trusted_proxy_hops <= 0 or not forwarded_for:
        return peer
    hops = [part.strip() for part in forwarded_for.split(",") if part.strip()]
    if not hops:
        return peer
    if len(hops) >= trusted_proxy_hops:
        return hops[-trusted_proxy_hops]
    return hops[0]


def client_ip(request: Request) -> str:
    settings = get_settings()
    return resolve_client_ip(
        request.client.host if request.client else None,
        request.headers.get("x-forwarded-for"),
        settings.trusted_proxy_hops,
    )


async def get_current_user(
    credentials: HTTPAuthorizationCredentials | None = Depends(bearer_scheme),
    db: AsyncSession = Depends(get_db),
) -> User:
    if credentials is None:
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Missing credentials.")

    user_id = decode_access_token(credentials.credentials)
    if user_id is None:
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Invalid or expired access token.")

    result = await db.execute(select(User).where(User.id == user_id, User.status == UserStatus.active))
    user = result.scalar_one_or_none()
    if user is None:
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Account not found or inactive.")

    return user


async def get_current_user_optional(
    credentials: HTTPAuthorizationCredentials | None = Depends(bearer_scheme),
    db: AsyncSession = Depends(get_db),
) -> User | None:
    """Same as `get_current_user` but returns None instead of 401 when no
    (or an invalid) token is present — for endpoints like job search that
    work for anonymous users but personalise (e.g. fit_bucket filtering)
    when a token is provided.
    """
    if credentials is None:
        return None
    user_id = decode_access_token(credentials.credentials)
    if user_id is None:
        return None
    result = await db.execute(select(User).where(User.id == user_id, User.status == UserStatus.active))
    return result.scalar_one_or_none()


async def require_admin(user: User = Depends(get_current_user)) -> User:
    """Gates the admin router (EPIC 8) — every view is meant to be
    audit-logged and role-restricted (US-8.4); this is the role gate.
    """
    if not user.is_admin:
        raise HTTPException(status.HTTP_403_FORBIDDEN, "Admin access required.")
    return user


__all__ = [
    "Redis",
    "Settings",
    "client_ip",
    "get_current_user",
    "get_current_user_optional",
    "get_db",
    "get_redis",
    "get_settings",
    "require_admin",
]
