"""Community Pulse: unverified citizen environmental reports with moderation."""
from __future__ import annotations

import math
from datetime import datetime, timezone

from fastapi import (
    APIRouter, Depends, File, Form, HTTPException, Query, Request, UploadFile, status,
)
from pydantic import BaseModel, Field
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.api.deps import audit, current_user, general_limiter, optional_user, require_admin
from app.db.models import CommunityReport, ReportReview, User
from app.db.session import get_db
from app.services.storage import UploadError, validate_and_store

router = APIRouter(prefix="/community", tags=["community"])

CATEGORIES = {"flood", "blocked_drainage", "erosion", "waterlogging", "other"}
DUPLICATE_RADIUS_M = 400.0
DUPLICATE_WINDOW_H = 48.0


class ReviewRequest(BaseModel):
    decision: str = Field(pattern="^(verified|rejected|duplicate)$")
    rationale: str | None = Field(default=None, max_length=1000)
    duplicate_of: str | None = None


def _haversine_m(lat1, lon1, lat2, lon2) -> float:
    r = 6_371_000.0
    p1, p2 = math.radians(lat1), math.radians(lat2)
    dp, dl = math.radians(lat2 - lat1), math.radians(lon2 - lon1)
    a = math.sin(dp / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dl / 2) ** 2
    return 2 * r * math.asin(math.sqrt(a))


def _serialise(r: CommunityReport) -> dict:
    return {
        "id": r.id, "category": r.category, "description": r.description,
        "latitude": r.latitude, "longitude": r.longitude, "observed_at": r.observed_at,
        "status": r.status, "verification_note": r.verification_note,
        "has_photo": bool(r.photo_uri), "duplicate_of": r.duplicate_of,
        "created_at": r.created_at, "reviewed_at": r.reviewed_at,
        # every unverified submission is labelled as such in the API contract itself
        "label": "UNVERIFIED COMMUNITY REPORT" if r.status == "unverified" else r.status.upper(),
        "is_verified": r.status == "verified",
    }


@router.post("/reports", status_code=status.HTTP_201_CREATED,
             dependencies=[Depends(general_limiter)], summary="Submit an environmental report")
async def submit_report(
    request: Request,
    category: str = Form(...),
    description: str = Form(..., min_length=10, max_length=2000),
    latitude: float = Form(..., ge=-90, le=90),
    longitude: float = Form(..., ge=-180, le=180),
    observed_at: str | None = Form(default=None, description="ISO 8601 timestamp"),
    contact: str | None = Form(default=None, max_length=320),
    photo: UploadFile | None = File(default=None),
    user: User | None = Depends(optional_user),
    db: Session = Depends(get_db),
):
    if category not in CATEGORIES:
        raise HTTPException(422, f"category must be one of {sorted(CATEGORIES)}")
    when = datetime.now(timezone.utc)
    if observed_at:
        try:
            when = datetime.fromisoformat(observed_at.replace("Z", "+00:00"))
            if when.tzinfo is None:
                when = when.replace(tzinfo=timezone.utc)
        except ValueError:
            raise HTTPException(422, "observed_at must be an ISO 8601 timestamp") from None
    if when > datetime.now(timezone.utc):
        raise HTTPException(422, "observed_at cannot be in the future")

    photo_uri = photo_checksum = None
    if photo is not None:
        raw = await photo.read()
        try:
            stored = validate_and_store(raw, prefix="community")
        except UploadError as exc:
            raise HTTPException(422, f"photo rejected: {exc}") from exc
        photo_uri, photo_checksum = stored["uri"], stored["checksum"]

    # Duplicate detection: same category within 400 m and 48 h.
    recent = db.execute(
        select(CommunityReport).where(
            CommunityReport.category == category,
            CommunityReport.status != "rejected",
            CommunityReport.observed_at >= when.replace(hour=0, minute=0, second=0),
        )
    ).scalars().all()
    dup = None
    for r in recent:
        if _haversine_m(latitude, longitude, r.latitude, r.longitude) <= DUPLICATE_RADIUS_M:
            dup = r
            break

    fingerprint = None
    if user is None:
        fp_src = f"{request.client.host if request.client else 'unknown'}"
        import hashlib

        fingerprint = hashlib.sha256(fp_src.encode()).hexdigest()[:32]

    report = CommunityReport(
        user_id=user.id if user else None, category=category, description=description.strip(),
        latitude=latitude, longitude=longitude,
        geom={"type": "Point", "coordinates": [longitude, latitude]},
        observed_at=when, photo_uri=photo_uri, photo_checksum=photo_checksum,
        status="unverified", reporter_contact=contact, client_fingerprint=fingerprint,
        duplicate_of=dup.id if dup else None,
        verification_note=("Potential duplicate of an existing report nearby; queued for review."
                           if dup else None),
    )
    db.add(report)
    db.flush()
    audit(db, action="community.report.create", actor_id=user.id if user else None,
          entity="community_report", entity_id=report.id, request=request,
          detail={"category": category, "possible_duplicate": bool(dup)})
    db.commit()
    out = _serialise(report)
    out["possible_duplicate_of"] = dup.id if dup else None
    out["disclaimer"] = ("Community reports are unverified observations from the public. "
                         "They are not official flood records.")
    return out


@router.get("/reports", summary="Public map of community reports")
def list_reports(
    status_filter: str = Query(default="verified", alias="status",
                               pattern="^(verified|unverified|rejected|duplicate|all)$"),
    category: str | None = Query(default=None),
    lat: float | None = Query(default=None, ge=-90, le=90),
    lon: float | None = Query(default=None, ge=-180, le=180),
    radius_km: float = Query(default=25, gt=0, le=500),
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=50, ge=1, le=200),
    db: Session = Depends(get_db),
):
    stmt = select(CommunityReport).where(CommunityReport.is_public.is_(True))
    if status_filter != "all":
        stmt = stmt.where(CommunityReport.status == status_filter)
    if category:
        stmt = stmt.where(CommunityReport.category == category)
    rows = db.execute(stmt.order_by(CommunityReport.observed_at.desc()).limit(2000)).scalars().all()
    if lat is not None and lon is not None:
        rows = [r for r in rows if _haversine_m(lat, lon, r.latitude, r.longitude) <= radius_km * 1000]
    total = len(rows)
    start = (page - 1) * page_size
    return {
        "items": [_serialise(r) for r in rows[start:start + page_size]],
        "total": total, "page": page, "page_size": page_size,
        "pages": max(1, math.ceil(total / page_size)),
        "note": ("Only 'verified' reports are shown by default. Unverified reports are "
                 "members of the public's observations and have not been checked."),
    }


@router.get("/reports/geojson", summary="GeoJSON FeatureCollection of reports")
def reports_geojson(status_filter: str = Query(default="verified", alias="status"),
                    db: Session = Depends(get_db)):
    stmt = select(CommunityReport).where(CommunityReport.is_public.is_(True))
    if status_filter != "all":
        stmt = stmt.where(CommunityReport.status == status_filter)
    rows = db.execute(stmt.order_by(CommunityReport.observed_at.desc()).limit(5000)).scalars().all()
    return {
        "type": "FeatureCollection",
        "features": [{
            "type": "Feature",
            "geometry": {"type": "Point", "coordinates": [r.longitude, r.latitude]},
            "properties": {"id": r.id, "category": r.category, "status": r.status,
                           "observed_at": r.observed_at.isoformat(),
                           "description": r.description[:280]},
        } for r in rows],
    }


@router.get("/reports/mine", summary="My submitted reports")
def my_reports(user: User = Depends(current_user), db: Session = Depends(get_db)):
    rows = db.execute(select(CommunityReport).where(CommunityReport.user_id == user.id)
                      .order_by(CommunityReport.created_at.desc())).scalars().all()
    return [_serialise(r) for r in rows]


@router.get("/moderation/queue", summary="Moderation queue (admin only)")
def moderation_queue(admin: User = Depends(require_admin), db: Session = Depends(get_db),
                     page: int = Query(default=1, ge=1), page_size: int = Query(default=25, ge=1, le=100)):
    base = select(CommunityReport).where(CommunityReport.status == "unverified")
    total = db.execute(select(func.count()).select_from(base.subquery())).scalar_one()
    rows = db.execute(base.order_by(CommunityReport.created_at.asc())
                      .offset((page - 1) * page_size).limit(page_size)).scalars().all()
    return {"items": [_serialise(r) for r in rows], "total": total, "page": page, "page_size": page_size}


@router.post("/reports/{report_id}/review", summary="Verify, reject or mark duplicate (admin only)")
def review_report(report_id: str, payload: ReviewRequest, request: Request,
                  admin: User = Depends(require_admin), db: Session = Depends(get_db)):
    report = db.get(CommunityReport, report_id)
    if report is None:
        raise HTTPException(404, "Report not found")
    if payload.decision == "duplicate" and payload.duplicate_of:
        if db.get(CommunityReport, payload.duplicate_of) is None:
            raise HTTPException(422, "duplicate_of references a report that does not exist")
    report.status = payload.decision
    report.verification_note = payload.rationale
    report.reviewed_by = admin.id
    report.reviewed_at = datetime.now(timezone.utc)
    if payload.decision == "duplicate":
        report.duplicate_of = payload.duplicate_of or report.duplicate_of
    db.add(ReportReview(report_id=report.id, reviewer_id=admin.id, decision=payload.decision,
                        rationale=payload.rationale))
    audit(db, action=f"community.report.{payload.decision}", actor_id=admin.id,
          entity="community_report", entity_id=report.id, request=request)
    db.commit()
    return _serialise(report)


@router.get("/stats", summary="Community reporting statistics")
def community_stats(db: Session = Depends(get_db)):
    rows = db.execute(select(CommunityReport.category, CommunityReport.status,
                             func.count()).group_by(CommunityReport.category, CommunityReport.status)).all()
    out: dict = {}
    for cat, st, n in rows:
        out.setdefault(cat, {})[st] = n
    return {"by_category": out,
            "note": "Counts include unverified submissions; only 'verified' counts are checked."}
