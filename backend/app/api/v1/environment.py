"""Environmental intelligence: assessment, terrain layers, susceptibility, provenance."""
from __future__ import annotations

import logging
from dataclasses import asdict

from fastapi import APIRouter, Depends, HTTPException, Query, status

from app.api.deps import general_limiter, optional_user
from app.db.models import User
from app.providers import raster
from app.providers.source_registry import SOURCES, all_sources, commercial_blockers
from app.services import assessment as svc

log = logging.getLogger(__name__)
router = APIRouter(tags=["environment"], dependencies=[Depends(general_limiter)])


def _bbox(lat: float, lon: float, half: float) -> tuple[float, float, float, float]:
    return (lon - half, lat - half, lon + half, lat + half)


@router.get("/assess", summary="Full environmental assessment for a point")
def assess_point(
    lat: float = Query(ge=-90, le=90),
    lon: float = Query(ge=-180, le=180),
    include_model: bool = Query(default=True, description="Include the ML susceptibility model"),
    user: User | None = Depends(optional_user),
):
    """Fuses live terrain, rainfall reanalysis, forecast, discharge and the susceptibility
    model. Unavailable providers are reported explicitly, never substituted."""
    try:
        return svc.assess(lat, lon, include_model=include_model)
    except ValueError as exc:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, str(exc)) from exc


@router.get("/assess/quick", summary="Lightweight nowcast only")
def assess_quick(lat: float = Query(ge=-90, le=90), lon: float = Query(ge=-180, le=180)):
    full = svc.assess(lat, lon)
    return {
        "location": full["location"], "assessed_at": full["assessed_at"],
        "nowcast": full["nowcast"],
        "susceptibility": (full["susceptibility"].get("result", {}).get("risk_category")
                           if full["susceptibility"].get("status") == "ok" else None),
        "data_mode": full["data_mode"], "cached": full.get("cached", False),
    }


@router.get("/susceptibility", summary="Static flood susceptibility (FutureCast baseline)")
def susceptibility(lat: float = Query(ge=-90, le=90), lon: float = Query(ge=-180, le=180)):
    from app.ml.inference import predict_point

    try:
        return predict_point(lat, lon).as_dict()
    except RuntimeError as exc:
        raise HTTPException(status.HTTP_503_SERVICE_UNAVAILABLE, str(exc)) from exc


@router.get("/terrain/layers", summary="Terrain rasters for EarthScope map overlays")
def terrain_layers(
    lat: float = Query(ge=-90, le=90),
    lon: float = Query(ge=-180, le=180),
    half_deg: float = Query(default=0.06, gt=0.002, le=0.5, description="half-span in degrees"),
    size: int = Query(default=96, ge=16, le=256),
):
    """Returns compact value grids for elevation, slope, HAND and relative elevation.

    Grids are deliberately small (<=256 px). Huge rasters must never be pushed into the
    browser, which is why this returns downsampled JSON rather than a raster service.
    """
    from app.ml.terrain import compute_terrain, terrain_summary

    b = _bbox(lat, lon, half_deg)
    try:
        tg = compute_terrain(b, max_size=size)
    except Exception as exc:
        raise HTTPException(status.HTTP_503_SERVICE_UNAVAILABLE,
                            f"terrain provider unavailable: {str(exc)[:200]}") from exc

    import numpy as np

    def grid(arr, nd=2):
        a = np.nan_to_num(arr, nan=-999.0)
        return {"values": np.round(a, nd).tolist(), "nodata": -999.0}

    rel = tg.rel_elev or {}
    return {
        "bounds": b,
        "shape": list(tg.elevation.shape),
        "summary": terrain_summary(tg),
        "layers": {
            "elevation": grid(tg.elevation, 2),
            "slope": grid(tg.slope_deg, 3),
            "hand": grid(tg.hand_m, 2),
            "twi": grid(tg.twi, 2),
            "rel_elev_1000m": grid(rel.get("1000m"), 2),
            "drainage": {"values": tg.drainage_mask.astype("int8").tolist()},
        },
        "provenance": {
            "source_id": "copernicus_dem_30",
            "licence": SOURCES["copernicus_dem_30"].licence,
            "attribution": SOURCES["copernicus_dem_30"].attribution,
            "kind": "observed",
            "note": "Elevation is a surface model (includes vegetation and buildings).",
        },
    }


@router.get("/landcover", summary="Land-cover composition for a window")
def landcover(
    lat: float = Query(ge=-90, le=90),
    lon: float = Query(ge=-180, le=180),
    half_deg: float = Query(default=0.02, gt=0.001, le=0.3),
):
    try:
        return raster.landcover_at(lat, lon, half_deg=half_deg)
    except Exception as exc:
        raise HTTPException(status.HTTP_503_SERVICE_UNAVAILABLE, f"land-cover unavailable: {exc}") from exc


@router.get("/rainfall", summary="Rainfall history (reanalysis) and forecast")
def rainfall(
    lat: float = Query(ge=-90, le=90),
    lon: float = Query(ge=-180, le=180),
    days_back: int = Query(default=30, ge=1, le=92),
):
    from app.providers.openmeteo import ForecastProvider, HistoricalRainfallProvider

    out: dict = {"location": {"latitude": lat, "longitude": lon}}
    try:
        h = HistoricalRainfallProvider()
        out["history"] = {**h.daily(lat, lon, days_back=days_back),
                          "kind": "reanalysis", "provider": "open_meteo_archive"}
        out["antecedent"] = h.antecedent_moisture_index(lat, lon)
    except Exception as exc:
        out["history"] = {"status": "unavailable", "error": str(exc)[:200]}
    try:
        out["forecast"] = {**ForecastProvider().precipitation_outlook(lat, lon, 72),
                           "kind": "forecast", "provider": "open_meteo_forecast"}
    except Exception as exc:
        out["forecast"] = {"status": "unavailable", "error": str(exc)[:200]}
    return out


@router.get("/discharge", summary="River discharge history and forecast (GloFAS)")
def discharge(lat: float = Query(ge=-90, le=90), lon: float = Query(ge=-180, le=180)):
    from app.providers.openmeteo import RiverDischargeProvider

    try:
        return {**RiverDischargeProvider().discharge(lat, lon), "kind": "forecast"}
    except Exception as exc:
        raise HTTPException(status.HTTP_503_SERVICE_UNAVAILABLE,
                            f"discharge provider unavailable: {str(exc)[:200]}") from exc


# ----------------------------- provenance ------------------------------
@router.get("/provenance/sources", summary="All data sources with licence and attribution")
def provenance_sources():
    return {
        "sources": all_sources(),
        "commercial_blockers": commercial_blockers(),
        "note": ("Licence and commercial-use terms were transcribed from each provider's "
                 "published terms. Re-verify before commercial launch."),
    }


@router.get("/provenance/sources/{source_id}", summary="Single data source detail")
def provenance_source(source_id: str):
    spec = SOURCES.get(source_id)
    if spec is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Unknown data source")
    return asdict(spec)
