from __future__ import annotations

from datetime import datetime

from pydantic import BaseModel, Field


class LocationCreate(BaseModel):
    name: str = Field(min_length=1, max_length=120)
    latitude: float = Field(ge=-90, le=90)
    longitude: float = Field(ge=-180, le=180)
    kind: str = Field(default="home", pattern="^(home|farm|business|other)$")
    admin_area: str | None = Field(default=None, max_length=120)
    notes: str | None = Field(default=None, max_length=1000)
    alert_enabled: bool = True


class LocationUpdate(BaseModel):
    name: str | None = Field(default=None, min_length=1, max_length=120)
    kind: str | None = Field(default=None, pattern="^(home|farm|business|other)$")
    admin_area: str | None = Field(default=None, max_length=120)
    notes: str | None = Field(default=None, max_length=1000)
    alert_enabled: bool | None = None


class LocationOut(BaseModel):
    id: str
    name: str
    kind: str
    latitude: float
    longitude: float
    admin_area: str | None
    notes: str | None
    alert_enabled: bool
    created_at: datetime

    model_config = {"from_attributes": True}


class GeocodeResult(BaseModel):
    display_name: str | None
    name: str | None
    latitude: float
    longitude: float
    type: str | None
    category: str | None
    in_nigeria: bool
    source: str
    # Optional enrichment supplied by the local gazetteer; absent for Nominatim results, so
    # existing clients that only read the fields above keep working untouched.
    state: str | None = None
    population: int | None = None
    elevation_m: int | None = None
    distance_km: float | None = None
    score: float | None = None
