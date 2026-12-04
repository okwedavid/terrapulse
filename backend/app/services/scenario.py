"""What-If Earth: transparent scenario simulator.

This is a deliberately simple, fully documented water-balance model - not a hydrodynamic
solver, not a forecast. It answers "if this much rain fell, would this terrain pond?", and
every term is exposed so the arithmetic can be checked by hand.

Model
-----
1. Runoff volume (SCS Curve Number, TR-55)
       S = 25400/CN - 254            (mm)
       Q = (P - 0.2S)^2 / (P + 0.8S)  for P > 0.2S, else 0
   CN is derived from the land-cover class and antecedent wetness:
       CN = CN_dry + (CN_wet - CN_dry) * saturation
2. Ponding depth
       depth = Q * runoff_retention - drainage_loss
   where runoff_retention scales with how flat and low the terrain is (relative
   elevation and HAND both reduce drainage), and drainage_loss grows with slope.

Inputs that are unknown are stated, not invented: soil texture is used to pick a
hydrologic soil group where SoilGrids has coverage, and defaults to group C with that
default clearly reported when it does not.
"""
from __future__ import annotations

from dataclasses import dataclass

# TR-55 curve numbers by hydrologic soil group for cover complexes matching the
# ESA WorldCover classes TerraPulse uses. Values from USDA-NRCS TR-55 Table 2-2.
CN_TABLE: dict[int, dict[str, float]] = {
    10: {"A": 36, "B": 60, "C": 73, "D": 79},   # tree cover / woods (good condition)
    20: {"A": 35, "B": 56, "C": 70, "D": 77},   # shrubland
    30: {"A": 49, "B": 69, "C": 79, "D": 84},   # grassland (fair condition)
    40: {"A": 67, "B": 78, "C": 85, "D": 89},   # cropland (straight row, poor)
    50: {"A": 89, "B": 92, "C": 94, "D": 95},   # built-up / impervious
    60: {"A": 77, "B": 86, "C": 91, "D": 94},   # bare ground
    80: {"A": 98, "B": 98, "C": 98, "D": 98},   # water - no infiltration
    90: {"A": 85, "B": 88, "C": 91, "D": 93},   # herbaceous wetland (wet, high runoff)
    95: {"A": 85, "B": 88, "C": 91, "D": 93},   # mangrove
}

SOIL_GROUP_BY_TEXTURE = {
    "Sandy": "A", "Loam": "B", "Silt loam": "B",
    "Clay loam": "C", "Clay": "D",
}

# TR-55 antecedent moisture condition conversions (NEH-630 chapter 4). These are NOT
# simple multipliers: a flat +40% on a built-up CN of 94 yields 132 and saturates at 100,
# which made the whole saturation sweep insensitive during testing.
def cn_amc_i(cn2: float) -> float:
    return 4.2 * cn2 / (10.0 - 0.058 * cn2)


def cn_amc_iii(cn2: float) -> float:
    return 23.0 * cn2 / (10.0 + 0.13 * cn2)


@dataclass
class ScenarioParams:
    rainfall_intensity_mm_h: float      # mm per hour
    duration_h: float                   # hours
    antecedent_saturation: float        # 0 = dry, 1 = saturated
    drainage_capacity_mm_h: float = 15.0

    def __post_init__(self) -> None:
        # Validate at construction: a negative rainfall rate previously flowed straight
        # through the water balance and produced meaningless negative ponding depths.
        if self.rainfall_intensity_mm_h < 0:
            raise ValueError("rainfall_intensity_mm_h must be >= 0")
        if self.rainfall_intensity_mm_h > 400:
            raise ValueError("rainfall_intensity_mm_h above 400 mm/h is outside the model's domain")
        if self.duration_h <= 0:
            raise ValueError("duration_h must be > 0")
        if not 0.0 <= self.antecedent_saturation <= 1.0:
            raise ValueError("antecedent_saturation must be within [0, 1]")
        if self.drainage_capacity_mm_h <= 0:
            raise ValueError("drainage_capacity_mm_h must be > 0")

    @property
    def total_rainfall_mm(self) -> float:
        return self.rainfall_intensity_mm_h * self.duration_h


def curve_number(landcover_class: int, soil_group: str, saturation: float) -> float:
    """CN interpolated continuously between TR-55 antecedent moisture conditions I/II/III."""
    table = CN_TABLE.get(int(landcover_class), CN_TABLE[50])
    cn2 = table.get(soil_group.upper(), table["C"])
    cn1, cn3 = cn_amc_i(cn2), cn_amc_iii(cn2)
    sat = min(1.0, max(0.0, saturation))
    if sat <= 0.5:
        cn = cn1 + (cn2 - cn1) * (sat / 0.5)
    else:
        cn = cn2 + (cn3 - cn2) * ((sat - 0.5) / 0.5)
    return float(min(98.0, max(30.0, cn)))


def runoff_mm(total_rainfall_mm: float, cn: float) -> float:
    """SCS curve-number direct runoff depth."""
    s = 25400.0 / cn - 254.0
    ia = 0.2 * s
    if total_rainfall_mm <= ia:
        return 0.0
    return ((total_rainfall_mm - ia) ** 2) / (total_rainfall_mm + 0.8 * s)


def simulate(params: ScenarioParams, *, landcover_class: int, soil_group: str | None,
             slope_deg: float, hand_m: float, rel_elev_m: float,
             drainage_capacity_mm_h: float | None = None) -> dict:
    p_total = params.total_rainfall_mm
    group = (soil_group or "C").upper()
    cn = curve_number(landcover_class, group, params.antecedent_saturation)
    q = runoff_mm(p_total, cn)

    # Retention: flat, low-lying terrain holds water. Bounded to [0.05, 0.95].
    flatness = max(0.0, 1.0 - min(slope_deg, 15.0) / 15.0)
    lowness = max(0.0, 1.0 - min(max(hand_m, 0.0), 20.0) / 20.0)
    retention = min(0.95, max(0.05, 0.45 * flatness + 0.35 * lowness + 0.20 * (1 if rel_elev_m <= 2 else 0.3)))

    cap = drainage_capacity_mm_h if drainage_capacity_mm_h is not None else params.drainage_capacity_mm_h
    drainage_loss = cap * params.duration_h * (0.4 + 0.6 * (1 - lowness))  # faster on higher ground
    ponded = max(0.0, q * retention - drainage_loss)

    if ponded < 1:
        band, meaning = "Negligible", "No meaningful ponding expected from these assumptions."
    elif ponded < 15:
        band, meaning = "Localised", "Puddles and short-lived surface water in low spots."
    elif ponded < 40:
        band, meaning = "Significant", "Access disruption likely; ground floors of vulnerable buildings may take water."
    elif ponded < 90:
        band, meaning = "Severe", "Deep standing water; expect road closure and property inundation."
    else:
        band, meaning = "Extreme", "Assumptions imply flooding beyond anything in the local record; treat as a stress test."

    return {
        "inputs": {
            "rainfall_intensity_mm_h": params.rainfall_intensity_mm_h,
            "duration_h": params.duration_h,
            "total_rainfall_mm": round(p_total, 1),
            "antecedent_saturation": params.antecedent_saturation,
            "drainage_capacity_mm_h": cap,
            "landcover_class": landcover_class,
            "soil_group": group,
            "soil_group_source": ("SoilGrids-derived" if soil_group else
                                  "defaulted to group C - SoilGrids had no coverage here"),
            "slope_deg": round(slope_deg, 3),
            "hand_m": round(hand_m, 2),
            "rel_elev_m": round(rel_elev_m, 2),
        },
        "intermediate": {
            "curve_number": round(cn, 1),
            "runoff_mm": round(q, 1),
            "runoff_coefficient": round(q / p_total, 3) if p_total > 0 else 0.0,
            "retention_factor": round(retention, 3),
            "drainage_loss_mm": round(drainage_loss, 1),
        },
        "result": {
            "ponding_depth_mm": round(ponded, 1),
            "ponding_depth_cm": round(ponded / 10, 1),
            "band": band,
            "meaning": meaning,
        },
        "engine": "SCS-CN water balance v1 (documented, not hydrodynamic)",
        "is_hypothetical": True,
    }
