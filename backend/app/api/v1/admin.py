"""User administration: who is a moderator, and who gets to decide that.

Split out from auth on purpose. Everything here requires `super_admin`, and every mutation is
audited, because the ability to grant moderation power is the most sensitive operation in the
system - it is what makes the community report queue's audit trail mean anything.
"""
from __future__ import annotations

import logging

from fastapi import APIRouter, Depends, HTTPException, Query, Request, status
from pydantic import BaseModel, Field
from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session

from app.api.deps import audit, current_user, require_super_admin
from app.db.models import User
from app.db.session import get_db

log = logging.getLogger(__name__)
router = APIRouter(prefix="/admin", tags=["admin"])

# Roles an owner may hand out. "super_admin" is deliberately absent: there is exactly one owner
# tier, promoted by the seed environment variables, never through the API. That keeps a single
# accountable person rather than an ever-growing set of co-owners.
ASSIGNABLE = {"public", "farmer", "business", "admin"}
ALL_ROLES = ASSIGNABLE | {"super_admin"}


class RoleUpdate(BaseModel):
    role: str = Field(pattern="^(public|farmer|business|admin)$")


def _user_out(u: User) -> dict:
    return {
        "id": u.id, "email": u.email, "display_name": u.display_name, "role": u.role,
        "organisation": u.organisation, "is_active": u.is_active,
        "is_verified": u.is_verified, "last_login_at": u.last_login_at,
        "created_at": u.created_at,
    }


@router.get("/users", summary="List users (super admin only)")
def list_users(
    q: str | None = Query(default=None, max_length=120, description="email or name fragment"),
    role: str | None = Query(default=None),
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=25, ge=1, le=100),
    admin: User = Depends(require_super_admin),
    db: Session = Depends(get_db),
):
    stmt = select(User)
    if q:
        like = f"%{q.lower()}%"
        stmt = stmt.where(or_(func.lower(User.email).like(like),
                              func.lower(User.display_name).like(like)))
    if role:
        if role not in ALL_ROLES:
            raise HTTPException(422, f"role must be one of {sorted(ALL_ROLES)}")
        stmt = stmt.where(User.role == role)
    total = db.execute(select(func.count()).select_from(stmt.subquery())).scalar_one()
    rows = db.execute(stmt.order_by(User.created_at.desc())
                      .offset((page - 1) * page_size).limit(page_size)).scalars().all()
    return {"items": [_user_out(u) for u in rows], "total": total, "page": page,
            "page_size": page_size, "assignable_roles": sorted(ASSIGNABLE)}


@router.patch("/users/{user_id}/role", summary="Grant or revoke a role (super admin only)")
def set_role(user_id: str, payload: RoleUpdate, request: Request,
             admin: User = Depends(require_super_admin), db: Session = Depends(get_db)):
    target = db.get(User, user_id)
    if target is None:
        raise HTTPException(404, "User not found")
    if target.id == admin.id:
        # Demoting yourself locks the only owner out of the very screen you would fix it on.
        raise HTTPException(409, "You cannot change your own role")
    if target.role == "super_admin":
        raise HTTPException(409, "The owner account's role can only be changed by the environment")
    if target.role == payload.role:
        return {"user": _user_out(target), "changed": False, "note": "Role already set"}

    previous = target.role
    target.role = payload.role
    audit(db, action="admin.user.role_change", actor_id=admin.id, entity="user",
          entity_id=target.id, request=request,
          detail={"from": previous, "to": payload.role, "email_domain": target.email.split("@")[-1]})
    db.commit()
    return {"user": _user_out(target), "changed": True, "previous_role": previous}


@router.patch("/users/{user_id}/active", summary="Enable or disable an account (super admin only)")
def set_active(user_id: str, active: bool = Query(...), request: Request = None,  # type: ignore[assignment]
               admin: User = Depends(require_super_admin), db: Session = Depends(get_db)):
    target = db.get(User, user_id)
    if target is None:
        raise HTTPException(404, "User not found")
    if target.id == admin.id:
        raise HTTPException(409, "You cannot disable your own account")
    if target.role == "super_admin":
        raise HTTPException(409, "The owner account cannot be disabled")
    target.is_active = active
    audit(db, action="admin.user.set_active", actor_id=admin.id, entity="user",
          entity_id=target.id, request=request, detail={"active": active})
    db.commit()
    return {"user": _user_out(target), "changed": True}


@router.get("/audit", summary="Recent privileged activity (super admin only)")
def recent_audit(
    limit: int = Query(default=50, ge=1, le=200),
    admin: User = Depends(require_super_admin),
    db: Session = Depends(get_db),
):
    """The last N privileged actions, so moderation and role changes can be checked."""
    from app.db.models import AuditLog

    rows = db.execute(
        select(AuditLog).where(AuditLog.action.like("community.%")
                               | AuditLog.action.like("admin.%")
                               | AuditLog.action.like("user.%"))
        .order_by(AuditLog.created_at.desc()).limit(limit)
    ).scalars().all()
    names = {u.id: (u.display_name or u.email)
             for u in db.execute(select(User)).scalars().all()}
    return {"items": [{
        "id": a.id, "action": a.action, "actor": names.get(a.actor_id or "", "system"),
        "entity": a.entity, "entity_id": a.entity_id, "detail": a.detail,
        "created_at": a.created_at,
    } for a in rows]}


@router.get("/me", summary="My own capabilities")
def capabilities(user: User = Depends(current_user)):
    """Single source of truth for the UI: what may this session show?

    The frontend hides the moderation console unless `can_moderate` is true, and only the owner
    sees role management. The server still enforces every check independently.
    """
    return {
        "id": user.id, "email": user.email, "display_name": user.display_name,
        "role": user.role,
        "can_moderate": user.role in ("admin", "super_admin"),
        "can_manage_users": user.role == "super_admin",
    }
