"""FastAPI dependencies: DB session, current user, role gates, rate limiting."""
from __future__ import annotations

import logging
from collections import defaultdict
from datetime import datetime, timedelta, timezone

from fastapi import Depends, HTTPException, Request, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.config import get_settings
from app.core.security import decode_token
from app.db.models import User
from app.db.session import get_db

log = logging.getLogger(__name__)
bearer = HTTPBearer(auto_error=False)


def optional_user(
    creds: HTTPAuthorizationCredentials | None = Depends(bearer),
    db: Session = Depends(get_db),
) -> User | None:
    if creds is None:
        return None
    try:
        payload = decode_token(creds.credentials)
    except Exception:
        return None
    if payload.get("type") != "access":
        return None
    user = db.get(User, payload.get("sub"))
    if user is None or not user.is_active:
        return None
    return user


def current_user(user: User | None = Depends(optional_user)) -> User:
    if user is None:
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Authentication required",
                            headers={"WWW-Authenticate": "Bearer"})
    return user


ADMIN_ROLES = ("admin", "super_admin")


def require_admin(user: User = Depends(current_user)) -> User:
    """Any moderator: may work the community report queue."""
    if user.role not in ADMIN_ROLES:
        raise HTTPException(status.HTTP_403_FORBIDDEN, "Administrator role required")
    return user


def require_super_admin(user: User = Depends(current_user)) -> User:
    """Only the owner: may grant and revoke roles.

    Deliberately separate from require_admin. An ordinary moderator can verify reports; letting
    them also mint new moderators (or themselves) would make the queue's audit trail meaningless.
    """
    if user.role != "super_admin":
        raise HTTPException(status.HTTP_403_FORBIDDEN, "Super administrator role required")
    return user


def require_roles(*roles: str):
    def _dep(user: User = Depends(current_user)) -> User:
        if user.role not in roles and user.role not in ADMIN_ROLES:
            raise HTTPException(status.HTTP_403_FORBIDDEN,
                                f"Requires one of roles: {', '.join(roles)}")
        return user

    return _dep


class RateLimiter:
    """Fixed-window in-memory limiter.

    Adequate for a single instance and for tests. For multi-instance production, back this
    with Redis (TERP_REDIS_URL) - documented in docs/DEPLOYMENT.md.
    """

    def __init__(self, per_minute: int):
        self.per_minute = per_minute
        self._hits: dict[str, list[datetime]] = defaultdict(list)
        self._lock = __import__("threading").Lock()

    def reset(self) -> None:
        """Clear all windows. Used by tests, and by operators after a config change."""
        with self._lock:
            self._hits.clear()

    def __call__(self, request: Request) -> None:
        if LIMITER_DISABLED:
            return
        key = f"{request.client.host if request.client else 'unknown'}:{request.url.path}"
        now = datetime.now(timezone.utc)
        window_start = now - timedelta(minutes=1)
        hits = [h for h in self._hits[key] if h > window_start]
        if len(hits) >= self.per_minute:
            raise HTTPException(status.HTTP_429_TOO_MANY_REQUESTS,
                                f"Rate limit exceeded ({self.per_minute}/minute)",
                                headers={"Retry-After": "60"})
        hits.append(now)
        self._hits[key] = hits


_settings = get_settings()
general_limiter = RateLimiter(_settings.rate_limit_per_minute)
auth_limiter = RateLimiter(_settings.auth_rate_limit_per_minute)

# In test runs the limiter is disabled unless a test explicitly exercises it, because
# module-level counters persist across tests and caused unrelated tests to fail with 429.
LIMITER_DISABLED = _settings.env == "test"


def reset_limiters() -> None:
    general_limiter.reset()
    auth_limiter.reset()


def audit(db: Session, *, action: str, actor_id: str | None = None, entity: str | None = None,
          entity_id: str | None = None, request: Request | None = None, detail: dict | None = None) -> None:
    from app.db.models import AuditLog
    from app.logging import correlation_id

    db.add(AuditLog(
        actor_id=actor_id, action=action, entity=entity, entity_id=entity_id,
        ip=(request.client.host if request and request.client else None),
        user_agent=(request.headers.get("user-agent", "")[:300] if request else None),
        detail=detail, correlation_id=correlation_id.get(),
    ))


def user_or_404(db: Session, user_id: str) -> User:
    user = db.execute(select(User).where(User.id == user_id)).scalar_one_or_none()
    if user is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Resource not found")
    return user
