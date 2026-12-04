"""Location search, saved locations (MyPlace) and reverse geocoding."""
from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, Query, Request, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.api.deps import audit, current_user, general_limiter, optional_user
from app.db.models import SavedLocation, User
from app.db.session import get_db
from app.schemas.location import GeocodeResult, LocationCreate, LocationOut, LocationUpdate
from app.services import geocode

router = APIRouter(tags=["locations"])


# ----------------------------- search ---------------------------------
@router.get("/geocode/search", response_model=list[GeocodeResult], dependencies=[Depends(general_limiter)])
def geocode_search(q: str = Query(min_length=2, max_length=120, description="Place name"),
                   limit: int = Query(default=8, ge=1, le=20),
                   country: str | None = Query(default="ng", description="ISO country filter, '' for global")):
    try:
        rows = geocode.search(q, limit=limit, country=country or None)
    except geocode.GeocodeError as exc:
        raise HTTPException(status.HTTP_503_SERVICE_UNAVAILABLE, str(exc)) from exc
    return rows


@router.get("/geocode/reverse", dependencies=[Depends(general_limiter)])
def geocode_reverse(lat: float = Query(ge=-90, le=90), lon: float = Query(ge=-180, le=180)):
    try:
        return geocode.reverse(lat, lon)
    except geocode.GeocodeError as exc:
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
