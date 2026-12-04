#!/usr/bin/env python3
"""Data ingestion CLI: register sources, ingest knowledge, and sample real observations.

    python -m ml.ingest --all
    python -m ml.ingest --sources          # register the data-source catalogue
    python -m ml.ingest --knowledge        # chunk + embed TerraGuide documents
    python -m ml.ingest --observations      # pull live observations for sample sites
    python -m ml.ingest --unosat            # download UNOSAT 2024 Nigeria flood extents
"""
from __future__ import annotations

import argparse
import hashlib
import sys
import time
from datetime import datetime, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from sqlalchemy import select  # noqa: E402

from app.config import get_settings  # noqa: E402
from app.db.models import (  # noqa: E402
    DataSource, Dataset, EnvironmentalObservation, IngestionJob,
)
from app.db.session import SessionLocal  # noqa: E402
from app.providers.source_registry import SOURCES  # noqa: E402

# Sample sites spanning Nigeria's hydrologies. Coordinates are settlement centroids from
# OpenStreetMap, not arbitrary points.
SITES = [
    ("Port Harcourt (Diobu)", "Rivers", 4.7770, 6.9980),
    ("Warri", "Delta", 5.5167, 5.7500),
    ("Yenagoa", "Bayelsa", 4.9247, 6.2642),
    ("Makurdi", "Benue", 7.7322, 8.5391),
    ("Lokoja", "Kogi", 7.8020, 6.7420),
    ("Onitsha", "Anambra", 6.1450, 6.7900),
    ("Benin City", "Edo", 6.3350, 5.6037),
    ("Lagos Island", "Lagos", 6.4550, 3.3841),
    ("Aba", "Abia", 5.1066, 7.3667),
    ("Abuja", "FCT", 9.0579, 7.4951),
]


def register_sources(db) -> int:
    n = 0
    for spec in SOURCES.values():
        row = db.get(DataSource, spec.id)
        payload = {
            "name": spec.name, "provider": spec.provider, "category": spec.category,
            "licence": spec.licence, "attribution": spec.attribution,
            "commercial_use": spec.commercial_use, "spatial_resolution": spec.spatial_resolution,
            "temporal_resolution": spec.temporal_resolution, "latency": spec.latency,
            "requires_credentials": spec.requires_credentials, "docs_url": spec.docs_url,
            "limitations": spec.limitations, "is_active": True,
        }
        if row is None:
            db.add(DataSource(id=spec.id, **payload))
            n += 1
        else:
            for k, v in payload.items():
                setattr(row, k, v)
    db.commit()
    return n


def ingest_knowledge(db) -> dict:
    from app.services.rag import ingest_documents

    return ingest_documents(db)


def ingest_observations(db, *, sites=None) -> dict:
    """Pull live observations and store them with full provenance.

    Values are only written when the provider actually returned them; a failed provider
    produces an IngestionJob marked 'failed' and no observation rows.
    """
    from app.providers import raster
    from app.providers.openmeteo import HistoricalRainfallProvider

    settings = get_settings()
    sites = sites or SITES
    total = 0
    for name, state, lat, lon in sites:
        job = IngestionJob(source_id="copernicus_dem_30", trigger="cli",
                           started_at=datetime.now(timezone.utc), status="running")
        db.add(job)
        db.flush()
        started = time.perf_counter()
        try:
            elev = raster.elevation_at(lat, lon)
            lc = raster.landcover_at(lat, lon)
            rain = HistoricalRainfallProvider().daily(lat, lon, days_back=30)
            now = datetime.now(timezone.utc)

            rows = [
                EnvironmentalObservation(
                    indicator="elevation", value=elev["elevation_m"], unit="m",
                    latitude=lat, longitude=lon,
                    geom={"type": "Point", "coordinates": [lon, lat]},
                    observed_at=now, source_id="copernicus_dem_30", ingest_job_id=job.id,
                    kind="observed", data_mode="real",
                    processing={"method": "median of 4 km DEM window", "relief_m": elev["relief_m"]},
                    raw=elev,
                ),
                EnvironmentalObservation(
                    indicator="landcover", value=float(lc["dominant_class"]),
                    value_text=lc["dominant_label"], unit="class",
                    latitude=lat, longitude=lon,
                    geom={"type": "Point", "coordinates": [lon, lat]},
                    observed_at=now, source_id="esa_worldcover_10", ingest_job_id=job.id,
                    kind="observed", data_mode="real",
                    processing={"method": "dominant class in 800 m window",
                                "built_up_fraction": lc["built_up_fraction"]},
                    raw={"composition": lc["composition"]},
                ),
                EnvironmentalObservation(
                    indicator="rainfall_30d", value=rain["total_mm"], unit="mm",
                    latitude=lat, longitude=lon,
                    geom={"type": "Point", "coordinates": [lon, lat]},
                    observed_at=now, source_id="open_meteo_archive", ingest_job_id=job.id,
                    kind="reanalysis", data_mode="real",
                    processing={"method": "sum of ERA5 daily precipitation",
                                "window": f"{rain['start']}..{rain['end']}",
                                "max_daily_mm": rain["max_daily_mm"]},
                    raw={"wet_days": rain["wet_days_ge_1mm"]},
                ),
            ]
            db.add_all(rows)
            job.status = "success"
            job.records_out = len(rows)
            total += len(rows)
        except Exception as exc:
            job.status = "failed"
            job.error = f"{type(exc).__name__}: {exc}"[:500]
            print(f"  {name}: FAILED {job.error[:120]}")
        finally:
            job.finished_at = datetime.now(timezone.utc)
            job.duration_ms = int((time.perf_counter() - started) * 1000)
            db.commit()
    return {"observations": total, "sites": len(sites)}


def ingest_unosat(db) -> dict:
    from app.ml.labels import fetch_unosat_extents

    settings = get_settings()
    try:
        ext = fetch_unosat_extents(Path(settings.cache_dir))
    except Exception as exc:
        return {"status": "failed", "error": str(exc)[:300]}
    job = IngestionJob(source_id="unosat_flood_extents", trigger="cli", status="success",
                       started_at=datetime.now(timezone.utc), finished_at=datetime.now(timezone.utc),
                       records_out=1 if ext.get("flood") is not None else 0)
    db.add(job)
    db.flush()
    slug = "unosat_nga_2024_flood_extents"
    ds = db.execute(select(Dataset).where(Dataset.slug == slug)).scalar_one_or_none()
    flood = ext.get("flood")
    bbox = list(flood.bounds) if flood is not None else None
    if ds is None:
        ds = Dataset(slug=slug, title="UNOSAT Nigeria flood extents, September 2024",
                     source_id="unosat_flood_extents", data_mode="real", format="geojson",
                     bbox=bbox, temporal_start=datetime(2024, 9, 5, tzinfo=timezone.utc),
                     temporal_end=datetime(2024, 9, 9, tzinfo=timezone.utc),
                     licence=SOURCES["unosat_flood_extents"].licence,
                     attribution=SOURCES["unosat_flood_extents"].attribution,
                     processing_history=[{"step": "downloaded", "at": ext.get("accessed_at")},
                                         {"step": "dissolved to single multi-geometry", "at": ext.get("accessed_at")}],
                     metadata_json={"attribution": ext.get("attribution"),
                                    "confidence": "To be evaluated",
                                    "field_validation": "Not yet field validated"})
        db.add(ds)
    db.commit()
    return {"status": "ok", "dataset": slug, "bbox": bbox,
            "note": "Validation-only layer; not used as pixel-accurate training truth."}


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--all", action="store_true")
    ap.add_argument("--sources", action="store_true")
    ap.add_argument("--knowledge", action="store_true")
    ap.add_argument("--observations", action="store_true")
    ap.add_argument("--unosat", action="store_true")
    args = ap.parse_args(argv)
    if not any([args.all, args.sources, args.knowledge, args.observations, args.unosat]):
        ap.print_help()
        return 1

    db = SessionLocal()
    try:
        if args.all or args.sources:
            n = register_sources(db)
            print(f"sources registered: {n} new")
        if args.all or args.knowledge:
            print("knowledge:", ingest_knowledge(db))
        if args.all or args.observations:
            print("observations:", ingest_observations(db))
        if args.all or args.unosat:
            print("unosat:", ingest_unosat(db))
    finally:
        db.close()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
