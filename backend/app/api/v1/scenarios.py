"""What-If Earth scenario simulation, comparison and saved scenarios."""
from __future__ import annotations

import json
from dataclasses import asdict

from fastapi import APIRouter, Depends, HTTPException, Query, Request, status
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.api.deps import audit, current_user, general_limiter, optional_user
from app.db.models import SimulationScenario, User
from app.db.session import get_db
from app.providers import raster
from app.services.scenario import SOIL_GROUP_BY_TEXTURE, ScenarioParams, simulate

router = APIRouter(tags=["scenarios"], dependencies=[Depends(general_limiter)])


class ScenarioRequest(BaseModel):
    latitude: float = Field(ge=-90, le=90)
    longitude: float = Field(ge=-180, le=180)
    rainfall_intensity_mm_h: float = Field(gt=0, le=400, description="Sustained rainfall rate")
    duration_h: float = Field(gt=0, le=72)
    antecedent_saturation: float = Field(ge=0, le=1, description="0 = dry, 1 = saturated")
    drainage_capacity_mm_h: float = Field(default=15.0, gt=0, le=200)
    name: str | None = Field(default=None, max_length=120)


def _terrain_context(lat: float, lon: float) -> dict:
    """Land-cover, soil group and local terrain used by the simulator."""
    from app.ml.terrain import compute_terrain
    from app.providers.soilgrids import SoilProvider

    lc = raster.landcover_at(lat, lon)
    tg = compute_terrain((lon - 0.01, lat - 0.01, lon + 0.01, lat + 0.01), max_size=48)
    import numpy as np

    hand = float(np.nanmedian(tg.hand_m))
    slope = float(np.nanmedian(tg.slope_deg))
    rel = tg.rel_elev or {}
    rel_v = float(np.nanmedian(rel.get("1000m"))) if rel.get("1000m") is not None else 0.0
    soil_group = None
    soil_note = "SoilGrids unavailable"
    try:
        sp = SoilProvider().profile(lat, lon)
        tex = sp.get("texture_class")
        if tex:
            soil_group = SOIL_GROUP_BY_TEXTURE.get(tex)
            soil_note = f"SoilGrids texture '{tex}' -> hydrologic soil group {soil_group}"
        else:
            soil_note = "SoilGrids returned no value here; defaulted to group C"
    except Exception as exc:
        soil_note = f"SoilGrids unavailable ({type(exc).__name__}); defaulted to group C"
    return {
        "landcover_class": int(lc["dominant_class"]),
        "landcover_label": lc["dominant_label"],
        "landcover_source": lc["source_url"],
        "soil_group": soil_group,
        "soil_note": soil_note,
        "slope_deg": slope, "hand_m": hand, "rel_elev_m": rel_v,
    }


@router.post("/scenarios/simulate", summary="Run a hypothetical scenario")
def run_scenario(payload: ScenarioRequest, request: Request,
                 user: User | None = Depends(optional_user), db: Session = Depends(get_db)):
    """All outputs are HYPOTHETICAL. This is not a forecast and is never labelled as one."""
    ctx = _terrain_context(payload.latitude, payload.longitude)
    params = ScenarioParams(
        rainfall_intensity_mm_h=payload.rainfall_intensity_mm_h, duration_h=payload.duration_h,
        antecedent_saturation=payload.antecedent_saturation,
        drainage_capacity_mm_h=payload.drainage_capacity_mm_h,
    )
    out = simulate(params, landcover_class=ctx["landcover_class"], soil_group=ctx["soil_group"],
                   slope_deg=ctx["slope_deg"], hand_m=ctx["hand_m"], rel_elev_m=ctx["rel_elev_m"])
    out["context"] = ctx
    out["location"] = {"latitude": payload.latitude, "longitude": payload.longitude}
    out["kind"] = "simulated"
    out["data_mode"] = "real"
    out["caveats"] = [
        "Hypothetical scenario: these numbers describe the model's arithmetic, not weather.",
        "Not a hydrodynamic simulation: no flow routing, channel capacity or tide interaction.",
        "Niger Delta tidal and backwater effects are NOT represented.",
        "Soil inputs fall back to hydrologic group C where SoilGrids has no coverage.",
    ]

    saved_id = None
    if user is not None:
        rec = SimulationScenario(
            user_id=user.id, name=payload.name or f"Scenario {payload.rainfall_intensity_mm_h:g}mm/h",
            latitude=payload.latitude, longitude=payload.longitude,
            params=payload.model_dump(), result=out["result"], engine_version="hydrology-0.1",
        )
        db.add(rec)
        db.flush()
        audit(db, action="scenario.create", actor_id=user.id, entity="simulation_scenario",
              entity_id=rec.id, request=request)
        db.commit()
        saved_id = rec.id
    out["scenario_id"] = saved_id
    return out


@router.post("/scenarios/compare", summary="Compare several scenarios side by side")
def compare_scenarios(payload: list[ScenarioRequest]):
    if not payload:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, "Provide at least one scenario")
    if len(payload) > 8:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, "At most 8 scenarios per comparison")
    rows = []
    ctx = _terrain_context(payload[0].latitude, payload[0].longitude)
    for p in payload:
        out = simulate(
            ScenarioParams(p.rainfall_intensity_mm_h, p.duration_h, p.antecedent_saturation,
                           p.drainage_capacity_mm_h),
            landcover_class=ctx["landcover_class"], soil_group=ctx["soil_group"],
            slope_deg=ctx["slope_deg"], hand_m=ctx["hand_m"], rel_elev_m=ctx["rel_elev_m"],
        )
        rows.append({
            "label": p.name or f"{p.rainfall_intensity_mm_h:g} mm/h x {p.duration_h:g} h",
            "params": p.model_dump(exclude={"name"}),
            "result": out["result"], "intermediate": out["intermediate"],
        })
    return {"context": ctx, "scenarios": rows, "kind": "simulated", "is_hypothetical": True}


@router.get("/scenarios/parameters", summary="Documented parameter ranges and their meaning")
def parameter_info():
    return {
        "parameters": [
            {"key": "rainfall_intensity_mm_h", "range": [0.5, 400], "unit": "mm/h",
             "meaning": "Sustained rainfall rate. NiMet classifies 7.6-50 mm/day as moderate rain; "
                        "convective downpours in Port Harcourt regularly exceed 50 mm/h for short bursts."},
            {"key": "duration_h", "range": [0.1, 72], "unit": "h",
             "meaning": "How long that rate is assumed to persist."},
            {"key": "antecedent_saturation", "range": [0, 1], "unit": "index",
             "meaning": "0 = dry season conditions, 1 = fully saturated. Shifts the curve number "
                        "between TR-55 antecedent moisture conditions I and III."},
            {"key": "drainage_capacity_mm_h", "range": [0.5, 200], "unit": "mm/h",
             "meaning": "Assumed drainage/soakaway removal rate. Low values represent blocked drains."},
        ],
        "engine": "SCS curve number (TR-55) water balance",
        "not_included": ["flow routing", "river channel capacity", "tidal/backwater effects",
                         "pumping", "building-level elevation"],
    }


@router.get("/scenarios", summary="List my saved scenarios")
def list_scenarios(user: User = Depends(current_user), db: Session = Depends(get_db)):
    rows = db.execute(select(SimulationScenario).where(SimulationScenario.user_id == user.id)
                      .order_by(SimulationScenario.created_at.desc()).limit(100)).scalars().all()
    return [{"id": r.id, "name": r.name, "params": r.params, "result": r.result,
             "latitude": r.latitude, "longitude": r.longitude,
             "created_at": r.created_at} for r in rows]


@router.get("/scenarios/{scenario_id}/export", summary="Export a scenario as GeoJSON + JSON")
def export_scenario(scenario_id: str, user: User = Depends(current_user), db: Session = Depends(get_db)):
    rec = db.get(SimulationScenario, scenario_id)
    if rec is None or rec.user_id != user.id:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Scenario not found")
    return {
        "type": "Feature",
        "geometry": {"type": "Point", "coordinates": [rec.longitude, rec.latitude]},
        "properties": {"name": rec.name, "params": rec.params, "result": rec.result,
                       "engine": rec.engine_version, "is_hypothetical": True},
    }
