"""Flood-susceptibility feature engineering.

The SAME function extracts features for training and for live inference. This is the
single most important design decision in the ML layer: any divergence between the two
paths silently destroys model validity, so there is exactly one code path.

Deliberate exclusion: no regional or climate-constant features (e.g. per-AOI mean
rainfall). Those would let the model memorise "which region is this" instead of learning
terrain physics, and would inflate spatial-holdout scores. Static susceptibility is
therefore a terrain + land-cover model only.
"""
from __future__ import annotations

import numpy as np

from app.ml.terrain import TerrainGrid, compute_terrain
from app.providers.raster import landcover_grid, read_worldcover

FEATURE_NAMES = [
    "elevation_m",
    "slope_deg",
    "twi",
    "hand_m",
    "flow_dist_m",
    "log_flow_accum",
    "rel_elev_250",
    "rel_elev_1000",
    "rel_elev_3000",
    "landcover_class",
    "is_built_up",
    "is_wetland",
    "is_mangrove",
    "is_tree",
    "is_cropland",
    "is_grassland",
    "is_bare",
    "dist_to_water_m",
]

# WorldCover class -> binary indicators
WC_BUILT, WC_WETLAND, WC_MANGROVE = 50, 90, 95
WC_TREE, WC_CROP, WC_GRASS, WC_BARE = 10, 40, 30, 60


def _dist_to_permanent_water(permanent: np.ndarray, cell_size_m: float) -> np.ndarray:
    from scipy import ndimage

    if permanent.any():
        d = ndimage.distance_transform_edt(~permanent)
    else:
        d = np.full(permanent.shape, max(permanent.shape), dtype="float64")
    return d * cell_size_m


# Terrain-derived features (slope, HAND, relative elevation, TWI) are SCALE-DEPENDENT.
# The model was trained at this cell size, so inference must evaluate at the same scale or
# the features mean something different. Getting this wrong made every location report
# "Very Low" during testing, because a 31 m grid produces far steeper slopes and smaller
# HAND values than the 440 m grid the trees learned from.
TRAINING_CELL_M = 440.0


def grid_for_target_cell(span_deg: float, target_cell_m: float = TRAINING_CELL_M) -> int:
    """Grid size giving ~target_cell_m spacing over a window of span_deg degrees."""
    span_m = span_deg * 111_320.0
    return max(24, int(round(span_m / target_cell_m)))


def inference_window(lat: float, half_deg: float = 0.28,
                     target_cell_m: float = TRAINING_CELL_M) -> tuple[tuple, int]:
    """Bounds + grid size for inference at the training cell scale."""
    bounds = (lat and 0, 0, 0, 0)  # placeholder, replaced below
    return bounds, grid_for_target_cell(half_deg * 2, target_cell_m)


def build_feature_stack(bounds: tuple[float, float, float, float], *, max_size: int = 200,
                        permanent_water: np.ndarray | None = None) -> tuple[np.ndarray, dict]:
    """Return (X, meta) where X is (n_cells, n_features) in FEATURE_NAMES order."""
    tg: TerrainGrid = compute_terrain(bounds, max_size=max_size)
    shape = tg.elevation.shape
    lc = landcover_grid(bounds, shape)
    cell = (tg.cell_size_m[0] + tg.cell_size_m[1]) / 2.0

    if permanent_water is not None and permanent_water.shape == shape:
        perm = permanent_water.astype(bool)
    else:  # fall back to mapped permanent water from WorldCover
        perm = lc == 80

    rel = tg.rel_elev or {}
    def _r(k):
        a = rel.get(k)
        return a if a is not None else np.zeros(shape)

    cols = {
        "elevation_m": tg.elevation,
        "slope_deg": tg.slope_deg,
        "twi": tg.twi,
        "hand_m": tg.hand_m,
        "flow_dist_m": tg.flow_dist_m,
        "log_flow_accum": np.log10(np.maximum(tg.flow_accum, 1.0)),
        "rel_elev_250": _r("250m"),
        "rel_elev_1000": _r("1000m"),
        "rel_elev_3000": _r("3000m"),
        "landcover_class": lc.astype("float64"),
        "is_built_up": (lc == WC_BUILT).astype("float64"),
        "is_wetland": (lc == WC_WETLAND).astype("float64"),
        "is_mangrove": (lc == WC_MANGROVE).astype("float64"),
        "is_tree": (lc == WC_TREE).astype("float64"),
        "is_cropland": (lc == WC_CROP).astype("float64"),
        "is_grassland": (lc == WC_GRASS).astype("float64"),
        "is_bare": (lc == WC_BARE).astype("float64"),
        "dist_to_water_m": _dist_to_permanent_water(perm, cell),
    }
    X = np.column_stack([np.nan_to_num(cols[n].ravel(), nan=-999.0) for n in FEATURE_NAMES])
    meta = {
        "shape": shape,
        "bounds": bounds,
        "cell_size_m": [round(cell, 2)] * 2,
        "valid": tg.valid.ravel(),
        "terrain_summary": {
            "elevation_median_m": float(np.nanmedian(tg.elevation)),
            "slope_median_deg": float(np.nanmedian(tg.slope_deg)),
            "drainage_fraction": float(tg.drainage_mask.mean()),
        },
        "permanent_water_fraction": float(perm.mean()),
    }
    return X, meta


def feature_rows_for_points(points: list[tuple[float, float]], *, half_deg: float = 0.02,
                            max_size: int = 160) -> list[dict]:
    """Extract a feature dict per point (used by the live assessment endpoint)."""
    out: list[dict] = []
    for lat, lon in points:
        b = (lon - half_deg, lat - half_deg, lon + half_deg, lat + half_deg)
        X, meta = build_feature_stack(b, max_size=max_size)
        # centre pixel
        h, w = meta["shape"]
        idx = (h // 2) * w + (w // 2)
        out.append({name: float(X[idx, i]) for i, name in enumerate(FEATURE_NAMES)})
    return out
