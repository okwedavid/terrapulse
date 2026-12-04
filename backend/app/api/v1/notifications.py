"""Notification preferences and event history."""
from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, Query, status
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.api.deps import current_user
from app.db.models import NotificationEvent, NotificationPreference, SavedLocation, User
from app.db.session import get_db
from app.services.assessment import assess
from app.services.notifications import evaluate_location

router = APIRouter(prefix="/notifications", tags=["notifications"])


class PreferenceIn(BaseModel):
    location_id: str | None = None
    channel: str = Field(default="email", pattern="^(email|in_app)$")
    risk_threshold: str = Field(default="high", pattern="^(moderate|high|very_high)$")
    rainfall_threshold_mm: float | None = Field(default=50.0, ge=0, le=1000)
    enabled: bool = True
    quiet_hours: str | None = Field(default=None, max_length=16)


@router.get("/preferences")
def list_preferences(user: User = Depends(current_user), db: Session = Depends(get_db)):
    rows = db.execute(select(NotificationPreference)
                      .where(NotificationPreference.user_id == user.id)).scalars().all()
    return [{"id": p.id, "location_id": p.location_id, "channel": p.channel,
             "risk_threshold": p.risk_threshold, "rainfall_threshold_mm": p.rainfall_threshold_mm,
             "enabled": p.enabled, "quiet_hours": p.quiet_hours} for p in rows]


@router.post("/preferences", status_code=status.HTTP_201_CREATED)
def create_preference(payload: PreferenceIn, user: User = Depends(current_user),
                      db: Session = Depends(get_db)):
    if payload.location_id:
        loc = db.get(SavedLocation, payload.location_id)
        if loc is None or loc.user_id != user.id:
            raise HTTPException(status.HTTP_404_NOT_FOUND, "Location not found")
    pref = NotificationPreference(
        user_id=user.id, location_id=payload.location_id, channel=payload.channel,
        risk_threshold={"moderate": "Moderate", "high": "High", "very_high": "Very High"}[payload.risk_threshold],
        rainfall_threshold_mm=payload.rainfall_threshold_mm, enabled=payload.enabled,
        quiet_hours=payload.quiet_hours,
    )
    db.add(pref)
    db.commit()
    return {"id": pref.id, "status": "created"}


@router.delete("/preferences/{pref_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_preference(pref_id: str, user: User = Depends(current_user), db: Session = Depends(get_db)):
    pref = db.get(NotificationPreference, pref_id)
    if pref is None or pref.user_id != user.id:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Preference not found")
    db.delete(pref)
    db.commit()


@router.get("/events", summary="My notification history")
def list_events(user: User = Depends(current_user), db: Session = Depends(get_db),
                limit: int = Query(default=50, ge=1, le=200)):
    rows = db.execute(select(NotificationEvent).where(NotificationEvent.user_id == user.id)
                      .order_by(NotificationEvent.created_at.desc()).limit(limit)).scalars().all()
    return [{"id": e.id, "event_type": e.event_type, "severity": e.severity, "title": e.title,
             "body": e.body, "status": e.status, "channel": e.channel,
             "created_at": e.created_at, "sent_at": e.sent_at} for e in rows]


@router.post("/check", summary="Evaluate thresholds for all my saved locations now")
def check_now(user: User = Depends(current_user), db: Session = Depends(get_db)):
    """Runs the same logic the scheduler would run. Useful for testing alert delivery."""
    locs = db.execute(select(SavedLocation).where(SavedLocation.user_id == user.id)).scalars().all()
    results = []
    for loc in locs:
        assessment = assess(loc.latitude, loc.longitude)
        events = evaluate_location(db, loc, assessment)
        results.append({"location": loc.name, "events_created": len(events),
                        "risk": (assessment.get("susceptibility", {}).get("result") or {}).get("risk_category")})
    return {"checked": len(locs), "results": results,
            "note": "Threshold alerts never fire on demonstration data."}
