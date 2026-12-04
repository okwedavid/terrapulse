"""Notification preferences, threshold evaluation and delivery.

Delivery is pluggable: ``console`` (default, writes to the log and marks the event sent -
safe for local dev and for Render logs), ``smtp`` (real email), or ``none`` (queue only).
Threshold checks never run against demonstration data.
"""
from __future__ import annotations

import logging
import smtplib
from datetime import datetime, timezone
from email.message import EmailMessage

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.config import get_settings
from app.db.models import NotificationEvent, NotificationPreference, SavedLocation

log = logging.getLogger(__name__)

RISK_ORDER = {"Very Low": 0, "Low": 1, "Moderate": 2, "High": 3, "Very High": 4}


def deliver(db: Session, event: NotificationEvent) -> str:
    settings = get_settings()
    if settings.notification_provider == "none":
        event.status = "queued"
        return event.status
    user = event.user_id
    if settings.notification_provider == "console":
        log.info("notification[console] to=%s title=%s body=%s", user, event.title, event.body[:200])
        event.status = "sent"
        event.sent_at = datetime.now(timezone.utc)
        return event.status
    if settings.notification_provider == "smtp":  # pragma: no cover - needs a real server
        from app.db.models import User

        recipient = db.get(User, user)
        if recipient is None:
            event.status, event.error = "failed", "recipient not found"
            return event.status
        msg = EmailMessage()
        msg["Subject"] = f"[TerraPulse] {event.title}"
        msg["From"] = settings.smtp_from
        msg["To"] = recipient.email
        msg.set_content(f"{event.body}\n\n--\nTerraPulse decision support. Not an official warning.\n")
        try:
            with smtplib.SMTP(settings.smtp_host, settings.smtp_port, timeout=30) as smtp:
                smtp.starttls()
                if settings.smtp_user:
                    smtp.login(settings.smtp_user, settings.smtp_password or "")
                smtp.send_message(msg)
            event.status, event.sent_at = "sent", datetime.now(timezone.utc)
        except Exception as exc:
            event.status, event.error = "failed", str(exc)[:300]
        return event.status
    event.status = "queued"
    return event.status


def evaluate_location(db: Session, location: SavedLocation, assessment: dict) -> list[NotificationEvent]:
    """Create events when configured thresholds are met. Returns the events created."""
    if assessment.get("data_mode") == "demo":
        return []  # never notify on demonstration data
    prefs = db.execute(select(NotificationPreference).where(
        NotificationPreference.user_id == location.user_id,
        NotificationPreference.enabled.is_(True),
        (NotificationPreference.location_id == location.id) | (NotificationPreference.location_id.is_(None)),
    )).scalars().all()
    if not prefs:
        return []

    sus = (assessment.get("susceptibility") or {})
    category = (sus.get("result") or {}).get("risk_category") if sus.get("status") == "ok" else None
    rainfall = None
    for ind in assessment.get("indicators", []):
        if ind["key"] == "rainfall_30d" and ind["status"] == "ok":
            rainfall = ind["value"]

    created: list[NotificationEvent] = []
    for pref in prefs:
        reasons = []
        if category and RISK_ORDER.get(category, -1) >= RISK_ORDER.get(pref.risk_threshold, 99):
            reasons.append(f"static flood susceptibility is {category}")
        if rainfall is not None and pref.rainfall_threshold_mm is not None and rainfall >= pref.rainfall_threshold_mm:
            reasons.append(f"30-day rainfall is {rainfall:.0f} mm (threshold {pref.rainfall_threshold_mm:.0f} mm)")
        if not reasons:
            continue
        # de-duplicate: one alert per preference per day
        today = datetime.now(timezone.utc).date()
        recent = db.execute(select(NotificationEvent).where(
            NotificationEvent.user_id == location.user_id,
            NotificationEvent.location_id == location.id,
            NotificationEvent.event_type == "threshold_breach",
        ).order_by(NotificationEvent.created_at.desc()).limit(1)).scalars().all()
        if recent and recent[0].created_at.date() == today:
            continue
        ev = NotificationEvent(
            user_id=location.user_id, location_id=location.id, event_type="threshold_breach",
            severity="warning" if RISK_ORDER.get(category or "", 0) >= 3 else "info",
            title=f"Threshold reached for {location.name}",
            body=("TerraPulse threshold alert: " + "; ".join(reasons) +
                  ". This is a decision-support signal, not an official warning. "
                  "Follow NiMet, NIHSA and NEMA guidance."),
            payload={"category": category, "rainfall_30d_mm": rainfall, "reasons": reasons},
            channel=pref.channel,
        )
        db.add(ev)
        db.flush()
        deliver(db, ev)
        created.append(ev)
    db.commit()
    return created
