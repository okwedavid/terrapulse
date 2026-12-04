"""Environmental report generation and retrieval."""
from __future__ import annotations

import logging
from pathlib import Path

from fastapi import APIRouter, Depends, HTTPException, Query, Request, Response, status
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.api.deps import audit, current_user, general_limiter, optional_user
from app.config import get_settings
from app.db.models import GeneratedReport, SavedLocation, User
from app.db.session import get_db
from app.services import geocode
from app.services.assessment import assess
from app.services.reports import build_location_report

log = logging.getLogger(__name__)
router = APIRouter(prefix="/reports", tags=["reports"])


class ReportRequest(BaseModel):
    latitude: float = Field(ge=-90, le=90)
    longitude: float = Field(ge=-180, le=180)
    location_name: str | None = Field(default=None, max_length=200)
    location_id: str | None = None
    save: bool = True


@router.post("/generate", summary="Generate a PDF environmental report")
def generate(payload: ReportRequest, request: Request,
             user: User | None = Depends(optional_user), db: Session = Depends(get_db)):
    name = payload.location_name
    if payload.location_id:
        if user is None:
            raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Sign in to report on a saved location")
        loc = db.get(SavedLocation, payload.location_id)
        if loc is None or loc.user_id != user.id:
            raise HTTPException(status.HTTP_404_NOT_FOUND, "Location not found")
        name = name or loc.name
    if not name:
        try:
            r = geocode.reverse(payload.latitude, payload.longitude)
            name = r.get("town") or r.get("state") or f"{payload.latitude:.4f}, {payload.longitude:.4f}"
        except Exception:
            name = f"{payload.latitude:.4f}, {payload.longitude:.4f}"

    assessment = assess(payload.latitude, payload.longitude)
    pdf, meta = build_location_report(assessment, location_name=name,
                                      generated_by=user.display_name if user else None)

    report_id = None
    if payload.save:
        settings = get_settings()
        out_dir = Path(settings.storage_dir) / "reports"
        out_dir.mkdir(parents=True, exist_ok=True)
        fname = f"{meta['checksum'][:16]}.pdf"
        (out_dir / fname).write_bytes(pdf)
        rec = GeneratedReport(
            user_id=user.id if user else None, location_id=payload.location_id,
            title=f"Environmental report — {name}", latitude=payload.latitude,
            longitude=payload.longitude, format="pdf", file_uri=f"local://reports/{fname}",
            checksum=meta["checksum"], data_mode=assessment.get("data_mode", "auto"),
            generated_ms=assessment.get("duration_ms"),
            snapshot={"risk_category": meta["risk_category"],
                      "susceptibility": assessment.get("susceptibility"),
                      "indicators": assessment.get("indicators"),
                      "nowcast": assessment.get("nowcast")},
        )
        db.add(rec)
        db.flush()
        report_id = rec.id
        audit(db, action="report.generate", actor_id=user.id if user else None,
              entity="generated_report", entity_id=rec.id, request=request)
        db.commit()

    filename = f"terrapulse-{name.replace(' ', '-')[:40].lower()}.pdf"
    return Response(content=pdf, media_type="application/pdf",
                    headers={"Content-Disposition": f'attachment; filename="{filename}"',
                             "X-TerraPulse-Report-Id": report_id or "",
                             "X-TerraPulse-Checksum": meta["checksum"]})


@router.get("", summary="My generated reports")
def list_reports(user: User = Depends(current_user), db: Session = Depends(get_db)):
    rows = db.execute(select(GeneratedReport).where(GeneratedReport.user_id == user.id)
                      .order_by(GeneratedReport.created_at.desc()).limit(100)).scalars().all()
    return [{"id": r.id, "title": r.title, "latitude": r.latitude, "longitude": r.longitude,
             "created_at": r.created_at, "format": r.format, "data_mode": r.data_mode,
             "risk_category": (r.snapshot or {}).get("risk_category")} for r in rows]


@router.get("/{report_id}/download", summary="Download a stored report")
def download(report_id: str, user: User = Depends(current_user), db: Session = Depends(get_db)):
    rec = db.get(GeneratedReport, report_id)
    if rec is None or rec.user_id != user.id:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Report not found")
    settings = get_settings()
    if not rec.file_uri or not rec.file_uri.startswith("local://"):
        raise HTTPException(status.HTTP_410_GONE, "Report file is no longer available")
    path = Path(settings.storage_dir) / rec.file_uri[len("local://"):]
    if not path.exists():
        raise HTTPException(status.HTTP_410_GONE, "Report file is no longer available")
    return Response(content=path.read_bytes(), media_type="application/pdf",
                    headers={"Content-Disposition": f'attachment; filename="terrapulse-{rec.id}.pdf"'})


@router.get("/{report_id}", summary="Report metadata and frozen snapshot")
def get_report(report_id: str, user: User = Depends(current_user), db: Session = Depends(get_db)):
    rec = db.get(GeneratedReport, report_id)
    if rec is None or rec.user_id != user.id:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Report not found")
    return {"id": rec.id, "title": rec.title, "created_at": rec.created_at,
            "checksum": rec.checksum, "data_mode": rec.data_mode,
            "snapshot": rec.snapshot,
            "note": "The snapshot is frozen evidence; later data changes do not alter it."}
