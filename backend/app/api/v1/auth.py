"""Authentication: registration, login, refresh, profile."""
from __future__ import annotations

from datetime import datetime, timezone

from fastapi import APIRouter, Depends, HTTPException, Request, status
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.api.deps import audit, auth_limiter, current_user
from app.core.security import create_token, decode_token, hash_password, refresh_token, verify_password
from app.db.models import SavedLocation, User
from app.db.session import get_db
from app.schemas.auth import (
    LoginRequest, ProfileUpdate, RefreshRequest, RegisterRequest, TokenResponse, UserOut,
)

router = APIRouter(prefix="/auth", tags=["auth"], dependencies=[Depends(auth_limiter)])

VALID_ROLES = {"public", "farmer", "business"}


def _token_bundle(user: User, expires: datetime) -> TokenResponse:
    return TokenResponse(
        access_token=create_token(user.id, role=user.role)[0],
        refresh_token=refresh_token(user.id, role=user.role)[0],
        expires_at=expires,
        user=UserOut.model_validate(user),
    )


@router.post("/register", response_model=TokenResponse, status_code=status.HTTP_201_CREATED)
def register(payload: RegisterRequest, request: Request, db: Session = Depends(get_db)):
    email = payload.email.lower().strip()
    existing = db.execute(select(User).where(func.lower(User.email) == email)).scalar_one_or_none()
    if existing:
        # Do not reveal whether the address is registered beyond this generic conflict.
        raise HTTPException(status.HTTP_409_CONFLICT, "An account with this email already exists")
    role = payload.role if payload.role in VALID_ROLES else "public"
    user = User(
        email=email, password_hash=hash_password(payload.password),
        display_name=(payload.display_name or email.split("@")[0])[:120],
        role=role, organisation=payload.organisation, marketing_consent=payload.marketing_consent,
    )
    db.add(user)
    db.flush()
    audit(db, action="user.register", actor_id=user.id, entity="user", entity_id=user.id, request=request)
    db.commit()
    token, exp = create_token(user.id, role=user.role)
    return TokenResponse(access_token=token,
                         refresh_token=refresh_token(user.id, role=user.role)[0],
                         expires_at=exp, user=UserOut.model_validate(user))


@router.post("/login", response_model=TokenResponse)
def login(payload: LoginRequest, request: Request, db: Session = Depends(get_db)):
    email = payload.email.lower().strip()
    user = db.execute(select(User).where(func.lower(User.email) == email)).scalar_one_or_none()
    if user is None or not verify_password(payload.password, user.password_hash):
        audit(db, action="auth.login_failed", request=request, detail={"email_domain": email.split("@")[-1]})
        db.commit()
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Invalid email or password")
    if not user.is_active:
        raise HTTPException(status.HTTP_403_FORBIDDEN, "Account disabled")
    user.last_login_at = datetime.now(timezone.utc)
    audit(db, action="auth.login", actor_id=user.id, entity="user", entity_id=user.id, request=request)
    db.commit()
    token, exp = create_token(user.id, role=user.role)
    return TokenResponse(access_token=token,
                         refresh_token=refresh_token(user.id, role=user.role)[0],
                         expires_at=exp, user=UserOut.model_validate(user))


@router.post("/refresh", response_model=TokenResponse)
def refresh(payload: RefreshRequest, db: Session = Depends(get_db)):
    try:
        claims = decode_token(payload.refresh_token)
    except Exception:
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Invalid or expired refresh token") from None
    if claims.get("type") != "refresh":
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Not a refresh token")
    user = db.get(User, claims.get("sub"))
    if user is None or not user.is_active:
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Account unavailable")
    token, exp = create_token(user.id, role=user.role)
    return TokenResponse(access_token=token,
                         refresh_token=refresh_token(user.id, role=user.role)[0],
                         expires_at=exp, user=UserOut.model_validate(user))


@router.get("/me", response_model=UserOut)
def me(user: User = Depends(current_user)):
    return UserOut.model_validate(user)


@router.patch("/me", response_model=UserOut)
def update_me(payload: ProfileUpdate, request: Request, user: User = Depends(current_user),
              db: Session = Depends(get_db)):
    if payload.display_name is not None:
        user.display_name = payload.display_name
    if payload.organisation is not None:
        user.organisation = payload.organisation
    if payload.marketing_consent is not None:
        user.marketing_consent = payload.marketing_consent
    audit(db, action="user.update_profile", actor_id=user.id, entity="user", entity_id=user.id, request=request)
    db.commit()
    return UserOut.model_validate(user)


@router.get("/me/export")
def export_my_data(user: User = Depends(current_user), db: Session = Depends(get_db)):
    """Data-subject access: everything TerraPulse stores about this account."""
    locations = db.execute(select(SavedLocation).where(SavedLocation.user_id == user.id)).scalars().all()
    return {
        "account": UserOut.model_validate(user).model_dump(),
        "saved_locations": [
            {"id": l.id, "name": l.name, "kind": l.kind, "latitude": l.latitude,
             "longitude": l.longitude, "admin_area": l.admin_area, "created_at": l.created_at.isoformat()}
            for l in locations
        ],
        "note": "Passwords are stored only as bcrypt hashes and cannot be exported.",
    }


@router.delete("/me", status_code=status.HTTP_204_NO_CONTENT)
def delete_me(request: Request, user: User = Depends(current_user), db: Session = Depends(get_db)):
    """Account deletion. Cascades to saved locations, preferences and notifications."""
    audit(db, action="user.delete", actor_id=user.id, entity="user", entity_id=user.id, request=request)
    db.delete(user)
    db.commit()
