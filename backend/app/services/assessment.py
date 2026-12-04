"""Point assessment: fuses terrain susceptibility, rainfall, forecast and discharge.

Non-negotiables enforced here
-----------------------------
1. Every indicator is tagged with its ``kind``: observed | reanalysis | forecast |
   predicted | simulated | reported. A user must never mistake a reanalysis for an
   observation or a susceptibility score for a forecast.
2. Every indicator carries provenance: source, licence, attribution, access time.
3. A failing provider is recorded as unavailable. It is never interpolated, defaulted
   or replaced with a plausible-looking number.
4. Demonstration data is only ever returned with ``data_mode="demo"`` and a visible flag.
"""
from __future__ import annotations

import logging
from concurrent.futures import ThreadPoolExecutor, as_completed
from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Any, Callable

from app.config import get_settings
from app.providers import raster
from app.providers.base import ProviderError, provenance_for
from app.providers.openmeteo import ForecastProvider, HistoricalRainfallProvider, RiverDischargeProvider
from app.providers.soilgrids import SoilProvider
from app.services.cache import assessment_cache

log = logging.getLogger(__name__)


@dataclass
class Indicator:
    key: str
    label: str
    value: Any
    unit: str | None
    kind: str                      # observed|reanalysis|forecast|predicted|simulated|reported
    source_id: str
    detail: dict = field(default_factory=dict)
    status: str = "ok"             # ok|unavailable|degraded
    error: str | None = None

    def as_dict(self) -> dict:
        d = {
            "key": self.key, "label": self.label, "value": self.value, "unit": self.unit,
            "kind": self.kind, "status": self.status,
            "source": self.source_id,
            "provenance": provenance_for(self.source_id, kind=self.kind).as_dict(),
        }
        if self.detail:
            d["detail"] = self.detail
        if self.error:
            d["error"] = self.error
        return d


def _guard(key: str, label: str, unit: str | None, kind: str, source: str,
           fn: Callable[[], Any]) -> Indicator:
    """Run a provider call, converting any failure into an explicit 'unavailable' indicator."""
    try:
        value = fn()
        return Indicator(key=key, label=label, value=value, unit=unit, kind=kind,
                         source_id=source, status="ok")
    except Exception as exc:
        log.warning("provider %s failed for %s: %s", source, key, exc)
        return Indicator(key=key, label=label, value=None, unit=unit, kind=kind,
                         source_id=source, status="unavailable",
                         error=f"{type(exc).__name__}: {str(exc)[:180]}")


def terrain_indicators(lat: float, lon: float) -> list[Indicator]:
    elev = _guard("elevation", "Elevation (median, 4 km window)", "m", "observed",
                  "copernicus_dem_30", lambda: raster.elevation_at(lat, lon))
    if elev.status == "ok":
        elev.detail = elev.value
        elev.value = elev.value["elevation_m"]
    lc = _guard("landcover", "Land cover (dominant class)", None, "observed",
                "esa_worldcover_10", lambda: raster.landcover_at(lat, lon))
    if lc.status == "ok":
        lc.detail = lc.value
        lc.value = lc.value["dominant_label"]
    return [elev, lc]


def rainfall_indicators(lat: float, lon: float) -> list[Indicator]:
    hist = _guard("rainfall_30d", "Rainfall, last 30 days (reanalysis)", "mm", "reanalysis",
                  "open_meteo_archive", lambda: HistoricalRainfallProvider().daily(lat, lon, days_back=30))
    if hist.status == "ok":
        api = _guard("antecedent_moisture", "Antecedent precipitation index (API30)", "mm", "reanalysis",
                     "open_meteo_archive",
                     lambda: HistoricalRainfallProvider().antecedent_moisture_index(lat, lon))
        hist.detail = {"total_mm": hist.value["total_mm"], "max_daily_mm": hist.value["max_daily_mm"],
                       "wet_days": hist.value["wet_days_ge_1mm"],
                       "consecutive_wet_days": hist.value["consecutive_wet_days_max"],
                       "series": hist.value["precip_mm_daily"]}
        hist.value = hist.value["total_mm"]
        return [hist, api]
    return [hist]


def forecast_indicators(lat: float, lon: float) -> list[Indicator]:
    fc = _guard("forecast_72h", "Forecast rainfall, next 72 h", "mm", "forecast",
                "open_meteo_forecast", lambda: ForecastProvider().precipitation_outlook(lat, lon, 72))
    if fc.status == "ok":
        fc.detail = {k: fc.value[k] for k in ("next_24h_mm", "next_48h_mm", "max_hourly_mm",
                                              "max_probability_pct", "series")}
        fc.value = fc.value["next_72h_mm"]
    return [fc]


def hydrology_indicators(lat: float, lon: float) -> list[Indicator]:
    q = _guard("river_discharge", "River discharge forecast (GloFAS)", "m³/s", "forecast",
               "open_meteo_flood", lambda: RiverDischargeProvider().discharge(lat, lon))
    if q.status == "ok":
        q.detail = {k: q.value.get(k) for k in ("latest_m3s", "forecast_peak_m3s", "p90_recent_m3s",
                                                "ratio_to_p90", "forecast")}
        q.value = q.value.get("forecast_peak_m3s")
    return [q]


def soil_indicators(lat: float, lon: float) -> list[Indicator]:
    s = _guard("soil", "Soil texture (0-5 cm)", None, "observed", "soilgrids_v2",
               lambda: SoilProvider().profile(lat, lon))
    if s.status == "ok" and not s.value.get("texture_class"):
        s.status = "degraded"
        s.error = ("SoilGrids returns no prediction for this location. The 250 m product has "
                   "genuine coverage gaps in the Niger Delta (confirmed null at Port Harcourt "
                   "and Benin City during testing). No value is imputed.")
        s.value = None
    return [s]


def susceptibility(lat: float, lon: float) -> dict:
    """Run the flood susceptibility model, or report honestly that it is unavailable."""
    from app.ml.inference import predict_point

    try:
        return {"status": "ok", "result": predict_point(lat, lon).as_dict()}
    except Exception as exc:
        log.warning("susceptibility model failed: %s", exc)
        return {"status": "unavailable", "error": f"{type(exc).__name__}: {str(exc)[:200]}"}


def assess(lat: float, lon: float, *, include_model: bool = True) -> dict:
    """Full point assessment. Providers run concurrently; partial failure is normal."""
    settings = get_settings()
    if not (-90 <= lat <= 90 and -180 <= lon <= 180):
        raise ValueError("latitude/longitude out of range")

    cache_key = f"assess:{round(lat,4)}:{round(lon,4)}:{include_model}:{settings.data_mode}"
    cached = assessment_cache.get(cache_key)
    if cached is not None:
        return {**cached, "cached": True}

    started = datetime.now(timezone.utc)
    indicators: list[Indicator] = []
    jobs = {
        "terrain": lambda: terrain_indicators(lat, lon),
        "rainfall": lambda: rainfall_indicators(lat, lon),
        "forecast": lambda: forecast_indicators(lat, lon),
        "hydrology": lambda: hydrology_indicators(lat, lon),
        "soil": lambda: soil_indicators(lat, lon),
    }
    with ThreadPoolExecutor(max_workers=5) as pool:
        futures = {pool.submit(fn): name for name, fn in jobs.items()}
        for fut in as_completed(futures):
            name = futures[fut]
            try:
                indicators.extend(fut.result())
            except Exception as exc:  # pragma: no cover - defensive
                log.exception("indicator group %s crashed", name)

    model_out = susceptibility(lat, lon) if include_model else {"status": "skipped"}

    ok = [i for i in indicators if i.status == "ok"]
    failed = [i for i in indicators if i.status == "unavailable"]
    degraded = [i for i in indicators if i.status == "degraded"]

    # Composite exposure signal. Deliberately NOT a single opaque "risk score": it only
    # combines the *current-conditions* drivers, and is null if the inputs are missing.
    drivers: dict[str, float] = {}
    if model_out.get("status") == "ok":
        drivers["susceptibility_probability"] = model_out["result"]["probability"]
    for ind in indicators:
        if ind.key == "antecedent_moisture" and ind.status == "ok":
            drivers["antecedent_moisture_normalised"] = ind.value["normalised"]
        if ind.key == "rainfall_30d" and ind.status == "ok":
            drivers["rainfall_30d_mm"] = ind.value
        if ind.key == "forecast_72h" and ind.status == "ok":
            drivers["forecast_72h_mm"] = ind.value
        if ind.key == "river_discharge" and ind.status == "ok" and ind.detail.get("ratio_to_p90"):
            drivers["discharge_ratio_to_p90"] = ind.detail["ratio_to_p90"]

    nowcast = _nowcast_signal(drivers, model_out)

    result = {
        "location": {"latitude": lat, "longitude": lon},
        "assessed_at": started.isoformat(),
        "duration_ms": round((datetime.now(timezone.utc) - started).total_seconds() * 1000, 1),
        "data_mode": settings.data_mode,
        "demonstration": settings.data_mode == "demo",
        "susceptibility": model_out,
        "indicators": [i.as_dict() for i in indicators],
        "nowcast": nowcast,
        "data_quality": {
            "indicators_ok": len(ok), "indicators_unavailable": len(failed),
            "indicators_degraded": len(degraded),
            "unavailable": [{"key": i.key, "source": i.source_id, "error": i.error} for i in failed],
            "degraded": [{"key": i.key, "source": i.source_id, "note": i.error} for i in degraded],
        },
        "definitions": {
            "susceptibility": "Static terrain predisposition to standing water. NOT a forecast.",
            "nowcast": "Current-conditions signal combining susceptibility with recent and forecast rainfall. Not an official warning.",
            "reanalysis": "A model reconstruction of past weather, not a station observation.",
        },
        "disclaimer": ("TerraPulse is a decision-support tool. It is not an official emergency "
                       "authority, does not issue warnings, and does not guarantee that flooding "
                       "will or will not occur. Always follow NiMet, NEMA and N-HSDA guidance."),
    }
    assessment_cache.set(cache_key, result)
    return {**result, "cached": False}


def _nowcast_signal(drivers: dict[str, float], model_out: dict) -> dict:
    """Transparent, additive current-conditions signal in [0, 1].

    Each component and its weight are exposed so the number is auditable. Missing inputs
    are excluded and the weights renormalised - never zero-filled, which would silently
    understate risk.
    """
    components: list[dict] = []
    weights = {
        "susceptibility_probability": 0.45,
        "antecedent_moisture_normalised": 0.20,
        "forecast_72h_mm": 0.20,
        "discharge_ratio_to_p90": 0.15,
    }
    norms = {"forecast_72h_mm": (0, 150), "discharge_ratio_to_p90": (0, 1.5)}

    for key, w in weights.items():
        if key not in drivers or drivers[key] is None:
            continue
        v = float(drivers[key])
        if key in norms:
            lo, hi = norms[key]
            v = min(1.0, max(0.0, (v - lo) / (hi - lo)))
        else:
            v = min(1.0, max(0.0, v))
        components.append({"component": key, "raw": drivers[key], "normalised": round(v, 3), "weight": w})

    if not components:
        return {"value": None, "label": None, "components": [],
                "reason": "insufficient data - no driver inputs were available"}

    total_w = sum(c["weight"] for c in components)
    value = sum(c["normalised"] * c["weight"] for c in components) / total_w
    if value < 0.15:
        label, guidance = "Quiet", "No elevated current-conditions signal from available data."
    elif value < 0.35:
        label, guidance = "Watchful", "Some drivers are elevated. Keep an eye on drainage and local forecasts."
    elif value < 0.55:
        label, guidance = "Elevated", "Several drivers are elevated. Clear drains and review your readiness plan."
    elif value < 0.75:
        label, guidance = "Significant", "Conditions resemble past problem periods. Prepare to move valuables and check official guidance."
    else:
        label, guidance = "Severe", "Multiple drivers are strongly elevated. Follow official guidance and be ready to act."

    return {
        "value": round(value, 3), "label": label, "guidance": guidance,
        "components": components, "weight_renormalised": round(1.0 / total_w if total_w else 0, 3),
        "note": ("Heuristic composite of current drivers with documented weights. Not a "
                 "calibrated probability and not an official warning."),
    }
