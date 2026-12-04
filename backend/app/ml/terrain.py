"""Terrain / hydrology feature derivation from a DEM.

We derive drainage properties directly from the Copernicus DEM window instead of
depending on a separate HydroSHEDS download, so every feature is traceable to the
same elevation surface the model was trained on.

Documented approximations
-------------------------
* D8 flow routing on a DSM (not a bare-earth DTM) - urban structures bias local flow.
* HAND here is a nearest-drainage approximation: stream cells are those with flow
  accumulation above a percentile threshold; HAND = elevation - elevation of the
  nearest stream cell (Euclidean nearest, not flow-path). It is a proxy, not the
  full HAND algorithm, and is labelled as such everywhere it is reported.
"""
from __future__ import annotations

import logging
from dataclasses import dataclass

import numpy as np
from scipy import ndimage

from app.providers.raster import read_dem

log = logging.getLogger(__name__)

_EPS = 1e-4  # metres; epsilon-fill increment for flat resolution


@dataclass
class TerrainGrid:
    elevation: np.ndarray        # metres
    slope_deg: np.ndarray
    flow_accum: np.ndarray       # upstream cell count (proxy)
    twi: np.ndarray              # topographic wetness index
    hand_m: np.ndarray           # height above nearest drainage approximation
    flow_dist_m: np.ndarray      # Euclidean distance to nearest drainage cell
    drainage_mask: np.ndarray    # bool
    transform: object
    bounds: tuple[float, float, float, float]
    cell_size_m: tuple[float, float]
    valid: np.ndarray
    stream_threshold_pct: float = 95.0
    rel_elev: dict | None = None


def _fill_sinks(dem: np.ndarray, valid: np.ndarray) -> np.ndarray:
    """Priority-flood depression filling (Barnes et al. 2014, simplified).

    Pushes an "elevation surface" inwards from the grid edge so enclosed pits are
    raised to their spill point while true outlets are preserved. Uses a heap, so
    it is O(n log n) and deterministic - training and inference see identical terrain.
    """
    import heapq

    rows, cols = dem.shape
    nodata = -1e9
    work = np.where(valid, dem, np.nan)
    if not np.isfinite(work).any():
        return dem.copy()
    out = np.full((rows, cols), np.inf, dtype="float64")
    seen = np.zeros((rows, cols), dtype=bool)
    heap: list[tuple[float, int, int]] = []

    # seed with all border cells
    for r in range(rows):
        for c in (0, cols - 1):
            if valid[r, c]:
                out[r, c] = work[r, c]
                seen[r, c] = True
                heapq.heappush(heap, (work[r, c], r, c))
    for c in range(cols):
        for r in (0, rows - 1):
            if valid[r, c] and not seen[r, c]:
                out[r, c] = work[r, c]
                seen[r, c] = True
                heapq.heappush(heap, (work[r, c], r, c))

    offs = [(-1, 0), (1, 0), (0, -1), (0, 1), (-1, -1), (-1, 1), (1, -1), (1, 1)]
    while heap:
        elev, r, c = heapq.heappop(heap)
        for dr, dc in offs:
            nr, nc = r + dr, c + dc
            if 0 <= nr < rows and 0 <= nc < cols and not seen[nr, nc] and valid[nr, nc]:
                seen[nr, nc] = True
                val = work[nr, nc]
                # EPSILON FILL: if the neighbour is not strictly higher, raise it by a
                # tiny increment so a monotonic downslope path to an outlet always
                # exists. Without this, D8 routing stalls on the flat delta and flow
                # accumulation never builds (a real bug we caught in testing).
                raised = val if val > elev + _EPS else elev + _EPS
                out[nr, nc] = raised
                heapq.heappush(heap, (raised, nr, nc))

    filled = np.where(valid & np.isfinite(out), out, work)
    return np.where(np.isfinite(filled), filled, nodata_fill(work))


def nodata_fill(work: np.ndarray) -> float:
    v = work[np.isfinite(work)]
    return float(np.nanmedian(v)) if v.size else 0.0


def _d8_directions(filled: np.ndarray, valid: np.ndarray) -> np.ndarray:
    """Return D8 direction codes (0..7) pointing downslope; -1 = sink/invalid."""
    rows, cols = filled.shape
    # neighbour offsets in a fixed D8 order (E, SE, S, SW, W, NW, N, NE)
    offs = [(0, 1), (1, 1), (1, 0), (1, -1), (0, -1), (-1, -1), (-1, 0), (-1, 1)]
    dist = np.array([1, np.sqrt(2), 1, np.sqrt(2), 1, np.sqrt(2), 1, np.sqrt(2)])
    best_slope = np.zeros((rows, cols), dtype=np.float32)
    direction = np.full((rows, cols), -1, dtype=np.int8)
    for k, ((dr, dc), d) in enumerate(zip(offs, dist, strict=False)):
        # neighbour value at (r+dr, c+dc): destination window is the grid shrunk on
        # the far side, source window is the grid shifted by the offset.
        shifted = np.full_like(filled, np.nan)
        dst_r = slice(max(0, -dr), rows - max(0, dr))
        dst_c = slice(max(0, -dc), cols - max(0, dc))
        src_r = slice(max(0, dr), rows - max(0, -dr))
        src_c = slice(max(0, dc), cols - max(0, -dc))
        shifted[dst_r, dst_c] = filled[src_r, src_c]
        slope = (filled - shifted) / d
        better = (slope > best_slope) & np.isfinite(slope)
        best_slope = np.where(better, slope, best_slope)
        direction = np.where(better, k, direction)
    direction[~valid] = -1
    direction[best_slope <= 0] = -1
    return direction


def _accumulate(direction: np.ndarray, valid: np.ndarray) -> np.ndarray:
    """Flow accumulation by processing cells in descending elevation order."""
    rows, cols = direction.shape
    accum = np.where(valid, 1.0, 0.0).astype(np.float32)
    # descending elevation order is required for correct cascade accumulation
    order = np.argsort(-_LAST_FILLED_REF[0], axis=None)
    offs = [(0, 1), (1, 1), (1, 0), (1, -1), (0, -1), (-1, -1), (-1, 0), (-1, 1)]
    flat_dir = direction.ravel()
    flat_acc = accum.ravel()
    for idx in order:
        d = flat_dir[idx]
        if d < 0:
            continue
        r, c = divmod(int(idx), cols)
        dr, dc = offs[d]
        nr, nc = r + dr, c + dc
        if 0 <= nr < rows and 0 <= nc < cols:
            flat_acc[nr * cols + nc] += flat_acc[idx]
    return flat_acc.reshape(rows, cols)


_LAST_FILLED_REF: list[np.ndarray] = [np.zeros((1, 1))]


def compute_terrain(bounds: tuple[float, float, float, float], *, max_size: int = 320,
                    stream_pct: float = 95.0) -> TerrainGrid:
    win = read_dem(bounds, max_size=max_size)
    dem = win.data.astype("float64")
    valid = np.isfinite(dem) & (dem > -1000)
    if valid.sum() < 100:
        raise ValueError("insufficient valid DEM cells for terrain analysis")

    lat_c = (bounds[1] + bounds[3]) / 2
    # metres per degree at this latitude
    m_per_deg_lat = 111_320.0
    m_per_deg_lon = 111_320.0 * np.cos(np.radians(lat_c))
    n_rows, n_cols = dem.shape
    dy = (bounds[3] - bounds[1]) / n_rows * m_per_deg_lat
    dx = (bounds[2] - bounds[0]) / n_cols * m_per_deg_lon

    filled = _fill_sinks(dem, valid)
    _LAST_FILLED_REF[0] = filled
    direction = _d8_directions(filled, valid)
    accum = _accumulate(direction, valid)

    # slope via gradient
    gy, gx = np.gradient(np.where(valid, filled, np.nan), dy, dx)
    slope_rad = np.arctan(np.hypot(gx, gy))
    slope_deg = np.degrees(slope_rad)
    slope_deg = np.where(valid, slope_deg, np.nan)

    # TWI = ln(a / tan(beta)); a = specific catchment area (cells * cell width)
    cell_w = (dx + dy) / 2.0
    sca = np.maximum(accum, 1.0) * cell_w
    tan_beta = np.maximum(np.tan(np.nan_to_num(slope_rad, nan=0.0)), 1e-4)
    twi = np.log(sca / tan_beta)
    twi = np.where(valid, twi, np.nan)

    # drainage network by accumulation percentile
    acc_valid = accum[valid]
    thresh = float(np.percentile(acc_valid, stream_pct))
    drainage_mask = valid & (accum >= thresh)

    # HAND approximation: elevation minus nearest D8-drainage elevation
    dist_cells = ndimage.distance_transform_edt(~drainage_mask, return_distances=True)
    flow_dist_m = dist_cells * cell_w
    near = ndimage.distance_transform_edt(
        ~drainage_mask, return_distances=False, return_indices=True
    )
    near_r, near_c = near[0], near[1]
    elev_at_drainage = np.where(valid, filled[near_r, near_c], np.nan)
    hand_m = np.where(valid, filled - elev_at_drainage, np.nan)
    hand_m = np.where(hand_m < 0, 0, hand_m)

    # Multi-scale relative elevation - the most robust flood-exposure proxy on flat
    # deltas, where absolute HAND collapses toward zero.
    elev_f = np.where(valid, filled, np.nan)
    rel_elev = {}
    for label, radius_cells in (("250m", max(2, int(250 / cell_w))),
                                ("1000m", max(3, int(1000 / cell_w))),
                                ("3000m", max(4, int(3000 / cell_w)))):
        # A naive median filter at these radii explodes: a 3 km radius on a ~31 m
        # inference grid needs a 193x193 kernel (~6 GB of rank-filter scratch). So we
        # decimate first, filter at reduced resolution, then upsample. The physical
        # scale is preserved because both grid spacing and kernel shrink together.
        med_filled = np.where(valid, elev_f, np.nanmedian(elev_f[valid]))
        factor = max(1, int(np.ceil(radius_cells / 12.0)))
        small = med_filled[::factor, ::factor]
        kernel = max(3, int(round((radius_cells * 2 + 1) / factor)))
        kernel = min(kernel | 1, (min(small.shape) - 1) | 1)
        if kernel >= 3 and min(small.shape) >= 3:
            smooth = ndimage.median_filter(small, size=kernel, mode="nearest")
        else:
            smooth = ndimage.uniform_filter(small, size=3, mode="nearest")
        local_med = ndimage.zoom(
            smooth, (elev_f.shape[0] / smooth.shape[0], elev_f.shape[1] / smooth.shape[1]),
            order=1, mode="nearest",
        )[: elev_f.shape[0], : elev_f.shape[1]]
        rel_elev[label] = np.where(valid, elev_f - local_med, np.nan)

    return TerrainGrid(
        elevation=np.where(valid, dem, np.nan), slope_deg=slope_deg, flow_accum=accum, twi=twi,
        hand_m=hand_m, flow_dist_m=flow_dist_m, drainage_mask=drainage_mask, transform=win.transform,
        bounds=bounds, cell_size_m=(dx, dy), valid=valid, stream_threshold_pct=stream_pct,
        rel_elev=rel_elev,
    )


def terrain_summary(tg: TerrainGrid) -> dict:
    v = tg.valid
    def q(a, p):
        arr = a[v]
        return round(float(np.nanpercentile(arr, p)), 3) if arr.size else None
    return {
        "elevation_m": {"median": q(tg.elevation, 50), "p10": q(tg.elevation, 10), "max": q(tg.elevation, 100)},
        "slope_deg": {"median": q(tg.slope_deg, 50), "p90": q(tg.slope_deg, 90)},
        "twi": {"median": q(tg.twi, 50), "p90": q(tg.twi, 90)},
        "hand_m": {"median": q(tg.hand_m, 50), "p90": q(tg.hand_m, 90)},
        "flow_distance_m": {"median": q(tg.flow_dist_m, 50), "p10": q(tg.flow_dist_m, 10)},
        "drainage_fraction": round(float(tg.drainage_mask.sum() / max(1, v.sum())), 4),
        "cell_size_m": [round(x, 1) for x in tg.cell_size_m],
        "grid_shape": list(tg.elevation.shape),
        "stream_threshold_pct": tg.stream_threshold_pct,
    }
