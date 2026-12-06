#!/usr/bin/env python3
"""Seed development data: roles, admin, a demo user, saved locations, community reports.

    python -m ml.seed

Demo accounts are created only when TERP_ENV != production. Their credentials are printed
so a new developer can log in immediately.
"""
from __future__ import annotations

import os
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from sqlalchemy import select  # noqa: E402

from app.config import get_settings  # noqa: E402
from app.core.security import hash_password  # noqa: E402
from app.db.models import (  # noqa: E402
    CommunityReport, Role, SavedLocation, User,
)
from app.db.session import SessionLocal  # noqa: E402
from ml.ingest import register_sources  # noqa: E402

ROLES = [
    ("public", "General public: view assessments, save locations, submit reports"),
    ("farmer", "Agricultural operator: adds crop-focused framing and seasonal planning"),
    ("business", "Business operator: property and asset exposure reporting"),
    ("admin", "Administrator: moderation queue, users, system configuration"),
    ("super_admin", "Super administrator: grants and revokes admin, moderates reports"),
]

DEMO_LOCATIONS = [
    ("Home - Diobu", "home", 4.7770, 6.9980, "Rivers"),
    ("Farm plot - Makurdi", "farm", 7.7322, 8.5391, "Benue"),
    ("Shop - Warri", "business", 5.5167, 5.7500, "Delta"),
]

DEMO_REPORTS = [
    ("flood", "Water covering the road near the market for about two hours after heavy rain.", 4.7960, 6.9840, "verified", 6),
    ("blocked_drainage", "Drain along the street is full of refuse; water backs up into the compound.", 4.7810, 7.0020, "verified", 3),
    ("erosion", "Gully widening at the edge of the road after the last storms.", 5.5100, 5.7600, "unverified", 1),
    ("waterlogging", "Standing water in the field for three days, crops affected.", 7.7300, 8.5350, "unverified", 2),
    ("flood", "Tidal water came up through the drains overnight.", 4.9200, 6.2600, "verified", 9),
]


def seed(db, *, allow_demo: bool) -> dict:
    n_roles = 0
    for name, desc in ROLES:
        if db.execute(select(Role).where(Role.name == name)).scalar_one_or_none() is None:
            db.add(Role(name=name, description=desc))
            n_roles += 1
    db.commit()
    created = {"roles": n_roles}

    settings = get_settings()

    # The owner account. Promoted here rather than through the API so that a fresh database
    # always has exactly one accountable super admin, and so that a redeploy repairs the role
    # if it was ever changed by hand. Re-running seed is idempotent.
    if settings.super_admin_email and settings.super_admin_password:
        owner_email = settings.super_admin_email.lower().strip()
        owner = db.execute(select(User).where(User.email == owner_email)).scalar_one_or_none()
        if owner is None:
            owner = User(email=owner_email,
                         password_hash=hash_password(settings.super_admin_password),
                         display_name="TerraPulse Owner", role="super_admin",
                         is_verified=True, is_active=True)
            db.add(owner)
            created["super_admin"] = owner_email
        else:
            if owner.role != "super_admin":
                owner.role = "super_admin"
            owner.is_active = True
            owner.is_verified = True
            created.setdefault("super_admin_promoted", owner_email)
        db.commit()

    if settings.admin_email and settings.admin_password:
        existing = db.execute(select(User).where(User.email == settings.admin_email.lower())).scalar_one_or_none()
        if existing is None:
            db.add(User(email=settings.admin_email.lower(),
                        password_hash=hash_password(settings.admin_password),
                        display_name="Administrator", role="admin", is_verified=True))
            created["admin"] = settings.admin_email
            db.commit()
        elif existing.role != "admin":
            existing.role = "admin"
            db.commit()

    if not allow_demo:
        return created

    # NOTE: .local / .test / .invalid are reserved domains and are rejected by
    # email-validator, which made these accounts impossible to log in with during testing.
    # Demo accounts therefore use example.com, a domain reserved by RFC 2606.
    demo_specs = [
        ("demo@example.com", "demo12345", "Demo User", "public"),
        ("farmer@example.com", "farmer12345", "Demo Farmer", "farmer"),
        ("admin@example.com", "admin12345", "Demo Admin", "admin"),
    ]
    made = []
    for email, pw, name, role in demo_specs:
        u = db.execute(select(User).where(User.email == email)).scalar_one_or_none()
        if u is None:
            u = User(email=email, password_hash=hash_password(pw), display_name=name,
                     role=role, is_verified=True)
            db.add(u)
            db.flush()
            made.append({"email": email, "password": pw, "role": role})
    db.commit()

    demo_user = db.execute(select(User).where(User.email == "demo@example.com")).scalar_one_or_none()
    if demo_user:
        for name, kind, lat, lon, state in DEMO_LOCATIONS:
            if db.execute(select(SavedLocation).where(SavedLocation.user_id == demo_user.id,
                                                     SavedLocation.name == name)).scalar_one_or_none() is None:
                db.add(SavedLocation(user_id=demo_user.id, name=name, kind=kind, latitude=lat,
                                     longitude=lon, admin_area=state,
                                     geom={"type": "Point", "coordinates": [lon, lat]}))
        db.commit()

    admin = db.execute(select(User).where(User.email == "admin@example.com")).scalar_one_or_none()
    if admin and db.execute(select(CommunityReport).limit(1)).scalar_one_or_none() is None:
        now = datetime.now(timezone.utc)
        for cat, desc, lat, lon, status, days_ago in DEMO_REPORTS:
            db.add(CommunityReport(
                user_id=demo_user.id if demo_user else None, category=cat, description=desc,
                latitude=lat, longitude=lon,
                geom={"type": "Point", "coordinates": [lon, lat]},
                observed_at=now - timedelta(days=days_ago), status=status,
                reviewed_by=admin.id if status != "unverified" else None,
                reviewed_at=now - timedelta(days=max(0, days_ago - 1)) if status != "unverified" else None,
                verification_note=("Confirmed against satellite imagery and a second report."
                                   if status == "verified" else None),
            ))
        db.commit()
    created["users"] = made
    return created


def main() -> int:
    settings = get_settings()
    allow_demo = not settings.is_production
    db = SessionLocal()
    try:
        register_sources(db)
        out = seed(db, allow_demo=allow_demo)
        print("seed complete:")
        print(f"  roles created: {out.get('roles', 0)}")
        if out.get("admin"):
            print(f"  admin user:    {out['admin']}")
        if out.get("users"):
            print("  demo accounts (development only - never present in production):")
            for u in out["users"]:
                print(f"    {u['email']:28s} {u['password']:14s} role={u['role']}")
        else:
            print("  demo accounts: skipped (already present or production)")
        print("  demo saved locations and community reports:", "from prior seed" if not allow_demo else "ensured")
    finally:
        db.close()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
