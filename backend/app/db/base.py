"""SQLAlchemy declarative base with dialect-aware geospatial types.

Production runs PostgreSQL+PostGIS and uses native GEOMETRY columns with GIST
indexes. Development/CI can run SQLite, where the same columns degrade to
GeoJSON TEXT so migrations and queries are identical in both worlds.
"""
from __future__ import annotations

import json
from datetime import datetime, timezone
from typing import Any

from sqlalchemy import DateTime, MetaData, String, func
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column
from sqlalchemy.types import TEXT, TypeDecorator

NAMING_CONVENTION = {
    "ix": "ix_%(column_0_label)s",
    "uq": "uq_%(table_name)s_%(column_0_name)s",
    "ck": "ck_%(table_name)s_%(constraint_name)s",
    "fk": "fk_%(table_name)s_%(column_0_name)s_%(referred_table_name)s",
    "pk": "pk_%(table_name)s",
}


class Geometry(TypeDecorator):
    """GeoJSON-backed geometry that becomes real PostGIS geometry on PostgreSQL.

    The GeoAlchemy2 DDL event helpers read ``spatial_index`` and ``use_typmod`` off whatever
    type ``load_dialect_impl`` returns, including when no dialect is available. These
    attributes therefore mirror what the real PostGIS type would report, so introspection is
    safe in every path (plain Table.create, Alembic op.create_table, and SQLite).
    """

    impl = TEXT
    cache_ok = True
    # Mirrored PostGIS type attributes consulted during DDL introspection.
    spatial_index = True
    use_typmod = True
    srid = 4326
    geometry_type = "GEOMETRY"

    def __init__(self, geometry_type: str = "GEOMETRY", srid: int = 4326):
        super().__init__()
        self.geometry_type = geometry_type
        self.srid = srid

    def load_dialect_impl(self, dialect):
        # GeoAlchemy2's DDL event helpers inspect column types with dialect=None when they run
        # outside a normal Table.create() (as happens under Alembic). Falling back to the
        # portable representation keeps that introspection safe instead of raising
        # AttributeError: 'NoneType' object has no attribute 'name'.
        if dialect is not None and dialect.name == "postgresql":
            from geoalchemy2.types import Geometry as PgGeometry  # optional at import time

            return dialect.type_descriptor(PgGeometry(geometry_type=self.geometry_type, srid=self.srid))
        if dialect is None:
            return TEXT()
        return dialect.type_descriptor(TEXT())

    def process_bind_param(self, value: Any, dialect):
        if value is None:
            return None
        if dialect.name == "postgresql":
            from geoalchemy2.elements import WKTElement

            geojson = value if isinstance(value, dict) else json.loads(value)
            from shapely.geometry import shape

            return WKTElement(shape(geojson).wkt, srid=self.srid)
        return json.dumps(value) if isinstance(value, dict) else value

    def process_result_value(self, value: Any, dialect):
        if value is None:
            return None
        if dialect.name == "postgresql":
            from geoalchemy2.shape import to_shape

            geom = to_shape(value)
            return geom.__geo_interface__
        try:
            return json.loads(value) if isinstance(value, str) else value
        except json.JSONDecodeError:
            return None


class Base(DeclarativeBase):
    metadata = MetaData(naming_convention=NAMING_CONVENTION)


def utcnow() -> datetime:
    return datetime.now(timezone.utc)


class TimestampMixin:
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, server_default=func.now())
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utcnow, onupdate=utcnow, server_default=func.now()
    )


__all__ = ["Base", "Geometry", "TimestampMixin", "utcnow", "String"]
