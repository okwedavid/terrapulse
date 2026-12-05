"""Location search, saved locations (MyPlace) and reverse geocoding."""
from __future__ import annotations

import logging

from fastapi import APIRouter, Depends, HTTPException, Query, Request, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.api.deps import audit, current_user, general_limiter, optional_user
from app.services.geocode import NIGERIA_BBOX
from app.db.models import SavedLocation, User
from app.db.session import get_db
from app.schemas.location import GeocodeResult, LocationCreate, LocationOut, LocationUpdate
from app.services import geocode
from app.services.gazetteer import gazetteer

log = logging.getLogger(__name__)

router = APIRouter(tags=["locations"])


# ----------------------------- search ---------------------------------
# Street-level queries ("12 Aba Road", "Shop 4, Wuse Market") are what the local gazetteer
# cannot answer; anything else is served from the offline index in a few milliseconds.
_STREET_HINTS = (" road", " street", " str ", " avenue", " ave ", " close", " crescent", " lane",
                 " drive", " way ", " plaza", " mall", " market", " junction", " bus stop",
                 " estate gate", " km ", " no.", " plot ", " building", " hotel", " school")


def _looks_street_level(q: str) -> bool:
    low = f" {q.lower().strip()} "
    if any(h in low for h in _STREET_HINTS):
        return True
    # A leading house number is a strong signal the user wants an address, not a settlement.
    return low.strip()[:1].isdigit()


@router.get("/geocode/search", response_model=list[GeocodeResult], dependencies=[Depends(general_limiter)])
def geocode_search(q: str = Query(min_length=2, max_length=120, description="Place name"),
                   limit: int = Query(default=8, ge=1, le=20),
                   country: str | None = Query(default="ng", description="ISO country filter, '' for global")):
    """Search Nigerian places.

    Local gazetteer first (instant, 64k settlements and districts), then Nominatim for the
    street-level addresses the gazetteer does not hold. The response shape is unchanged; the
    gazetteer simply fills in a few extra optional fields.
    """
    rows: list[dict] = []
    if (country or "ng").lower() in ("ng", "nga", "nigeria"):
        rows = gazetteer.search(q, limit=limit)
        if len(rows) >= limit or (rows and not _looks_street_level(q)):
            return rows

    if _looks_street_level(q) or not rows:
        try:
            remote = geocode.search(q, limit=limit, country=country or None)
        except geocode.GeocodeError:
            # Never fail the request because the remote geocoder is down or throttled - the
            # local results (possibly none) are still a valid answer.
            log.warning("remote geocoder unavailable for %r", q)
            remote = []
        if remote:
            seen = {(round(r["latitude"], 4), round(r["longitude"], 4)) for r in rows}
            for r in remote:
                key = (round(r["latitude"], 4), round(r["longitude"], 4))
                if key not in seen:
                    rows.append({**r, "source": r.get("source") or "nominatim"})
                    seen.add(key)
    return rows[:limit]


@router.get("/geocode/nearest", response_model=list[GeocodeResult], dependencies=[Depends(general_limiter)])
def geocode_nearest(lat: float = Query(ge=-90, le=90), lon: float = Query(ge=-180, le=180),
                    limit: int = Query(default=3, ge=1, le=10)):
    """Nearest named places to a coordinate - labels a dropped pin or a raw GPS fix offline."""
    if not (NIGERIA_BBOX[0] <= lon <= NIGERIA_BBOX[2] and NIGERIA_BBOX[1] <= lat <= NIGERIA_BBOX[3]):
        return []
    return gazetteer.nearest(lat, lon, limit=limit)


@router.get("/geocode/reverse", dependencies=[Depends(general_limiter)])
def geocode_reverse(lat: float = Query(ge=-90, le=90), lon: float = Query(ge=-180, le=180)):
    # Prefer the local index for a fast, always-available label; Nominatim adds street detail.
    local = gazetteer.nearest(lat, lon, limit=1) if (
        NIGERIA_BBOX[0] <= lon <= NIGERIA_BBOX[2] and NIGERIA_BBOX[1] <= lat <= NIGERIA_BBOX[3]
    ) else []
    try:
        remote = geocode.reverse(lat, lon)
        if local and isinstance(remote, dict):
            remote.setdefault("nearest_place", local[0])
            return remote
        return remote
    except geocode.GeocodeError as exc:
        if local:
            return {"display_name": local[0]["display_name"], **local[0], "source": "geonames"}
        raise HTTPException(status.HTTP_503_SERVICE_UNAVAILABLE, str(exc)) from exc


# ------------------------- saved locations -----------------------------
@router.get("/locations", response_model=list[LocationOut])
def list_locations(user: User = Depends(current_user), db: Session = Depends(get_db)):
    rows = db.execute(
        select(SavedLocation).where(SavedLocation.user_id == user.id).order_by(SavedLocation.created_at.desc())
    ).scalars().all()
    return [LocationOut.model_validate(r) for r in rows]


@router.post("/locations", response_model=LocationOut, status_code=status.HTTP_201_CREATED)
def create_location(payload: LocationCreate, request: Request, user: User = Depends(current_user),
                    db: Session = Depends(get_db)):
    clash = db.execute(select(SavedLocation).where(
        SavedLocation.user_id == user.id, SavedLocation.name == payload.name)).scalar_one_or_none()
    if clash:
        raise HTTPException(status.HTTP_409_CONFLICT, "You already have a saved location with that name")
    loc = SavedLocation(
        user_id=user.id, name=payload.name, kind=payload.kind,
        latitude=payload.latitude, longitude=payload.longitude,
        geom={"type": "Point", "coordinates": [payload.longitude, payload.latitude]},
        admin_area=payload.admin_area, notes=payload.notes, alert_enabled=payload.alert_enabled,
    )
    db.add(loc)
    db.flush()
    audit(db, action="location.create", actor_id=user.id, entity="saved_location", entity_id=loc.id,
          request=request, detail={"kind": payload.kind})
    db.commit()
    return LocationOut.model_validate(loc)


def _owned(db: Session, user: User, location_id: str) -> SavedLocation:
    loc = db.get(SavedLocation, location_id)
    # Deliberately return 404 (not 403) for another user's location so IDs cannot be probed.
    if loc is None or loc.user_id != user.id:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Location not found")
    return loc


@router.get("/locations/{location_id}", response_model=LocationOut)
def get_location(location_id: str, user: User = Depends(current_user), db: Session = Depends(get_db)):
    return LocationOut.model_validate(_owned(db, user, location_id))


@router.patch("/locations/{location_id}", response_model=LocationOut)
def update_location(location_id: str, payload: LocationUpdate, request: Request,
                    user: User = Depends(current_user), db: Session = Depends(get_db)):
    loc = _owned(db, user, location_id)
    for field, value in payload.model_dump(exclude_unset=True).items():
        setattr(loc, field, value)
    audit(db, action="location.update", actor_id=user.id, entity="saved_location", entity_id=loc.id,
          request=request)
    db.commit()
    return LocationOut.model_validate(loc)


@router.delete("/locations/{location_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_location(location_id: str, request: Request, user: User = Depends(current_user),
                    db: Session = Depends(get_db)):
    loc = _owned(db, user, location_id)
    audit(db, action="location.delete", actor_id=user.id, entity="saved_location", entity_id=loc.id,
          request=request)
    db.delete(loc)
    db.commit()


@router.get("/locations/{location_id}/export")
def export_location(location_id: str, user: User = Depends(current_user), db: Session = Depends(get_db)):
    loc = _owned(db, user, location_id)
    return {
        "type": "Feature",
        "geometry": {"type": "Point", "coordinates": [loc.longitude, loc.latitude]},
        "properties": {"name": loc.name, "kind": loc.kind, "admin_area": loc.admin_area,
                       "alert_enabled": loc.alert_enabled, "created_at": loc.created_at.isoformat()},
    }
