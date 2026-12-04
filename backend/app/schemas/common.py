"""Shared response models. OpenAPI schemas are generated from these."""
from __future__ import annotations

from typing import Any, Generic, Literal, TypeVar

from pydantic import BaseModel, Field

T = TypeVar("T")


class Page(BaseModel, Generic[T]):
    items: list[T]
    total: int
    page: int = 1
    page_size: int = 20
    pages: int = 1


class ErrorDetail(BaseModel):
    code: str
    message: str
    detail: Any | None = None


class HealthResponse(BaseModel):
    status: Literal["ok", "degraded", "down"]
    version: str
    env: str
    data_mode: str
    checks: dict[str, Any]
    uptime_s: float


class Provenance(BaseModel):
    source_id: str
    source_name: str
    licence: str
    attribution: str
    accessed_at: str
    data_mode: str
    kind: str
    processing: list[str] = Field(default_factory=list)


class GeoPoint(BaseModel):
    latitude: float = Field(ge=-90, le=90)
    longitude: float = Field(ge=-180, le=180)


class PointQuery(BaseModel):
    lat: float = Field(ge=-90, le=90, description="WGS84 latitude")
    lon: float = Field(ge=-180, le=180, description="WGS84 longitude")
