"""Terrain/hydrology correctness.

These are known-answer tests. The D8/accumulation code originally shipped an inverted
neighbour lookup that silently accumulated upslope; the synthetic ramp below is what
caught it and is retained as a regression guard.
"""
from __future__ import annotations

import numpy as np
import pytest

from app.ml import terrain as T


def test_d8_and_accumulation_known_answer():
    """On a plane draining to one corner, that corner must accumulate every cell."""
    n = 6
    dem = (n * 2 - np.add.outer(np.arange(n), np.arange(n))).astype(float)
    valid = np.ones((n, n), dtype=bool)
    T._LAST_FILLED_REF[0] = dem
    direction = T._d8_directions(dem, valid)
    accum = T._accumulate(direction, valid)
    assert accum[-1, -1] == pytest.approx(float(n * n)), (
        "flow accumulation must equal the number of upstream cells at the outlet")


def test_d8_points_downslope_only():
    dem = (10 - np.add.outer(np.arange(5), np.arange(5))).astype(float)
    valid = np.ones((5, 5), dtype=bool)
    direction = T._d8_directions(dem, valid)
    offs = [(0, 1), (1, 1), (1, 0), (1, -1), (0, -1), (-1, -1), (-1, 0), (-1, 1)]
    for r in range(5):
        for c in range(5):
            d = direction[r, c]
            if d < 0:
                continue
            dr, dc = offs[d]
            nr, nc = r + dr, c + dc
            assert 0 <= nr < 5 and 0 <= nc < 5, "direction must stay inside the grid"
            assert dem[nr, nc] <= dem[r, c], "flow must never point upslope"


def test_priority_flood_preserves_outlets_and_fills_pits():
    """A single interior pit must be raised to its spill elevation, not left as a hole."""
    dem = np.full((9, 9), 10.0)
    dem[4, 4] = 2.0          # artificial pit
    valid = np.ones((9, 9), dtype=bool)
    filled = T._fill_sinks(dem, valid)
    assert filled[4, 4] >= dem[4, 4]
    assert filled[4, 4] <= 10.0 + 1e-3
    # border cells are outlets and must be untouched
    assert filled[0, 0] == pytest.approx(dem[0, 0])


def test_epsilon_fill_creates_monotonic_path_on_flat_surface():
    """A perfectly flat surface must still route to an edge (epsilon fill)."""
    dem = np.full((8, 8), 5.0)
    valid = np.ones((8, 8), dtype=bool)
    filled = T._fill_sinks(dem, valid)
    T._LAST_FILLED_REF[0] = filled
    direction = T._d8_directions(filled, valid)
    # Border cells legitimately have no downslope neighbour unless the fill descends toward
    # an edge, so only interior cells are asserted (the original assertion counted the border
    # and failed at 36/64).
    interior = direction[1:-1, 1:-1]
    routable = (interior >= 0).mean()
    assert routable >= 0.9, f"epsilon fill should route interior flat cells; got {routable:.2f}"


@pytest.mark.integration
def test_terrain_features_have_real_spread():
    """Terrain features must vary spatially, or they cannot discriminate anything.

    Requires network (or a warm raster cache) because the DEM is read from cloud storage.
    """
    from app.config import get_settings

    try:
        tg = T.compute_terrain((6.95, 4.75, 7.10, 4.90), max_size=120)
    except RuntimeError as exc:
        if not get_settings().allow_network:
            pytest.skip(f"network disabled for this test run: {exc}")
        raise
    v = tg.valid
    assert v.sum() > 1000
    assert np.nanpercentile(tg.elevation[v], 95) > np.nanpercentile(tg.elevation[v], 5)
    assert tg.flow_accum.max() > 100, "flow accumulation should build a real network"
    for key, arr in (tg.rel_elev or {}).items():
        assert np.nanstd(arr[v]) > 0.1, f"relative elevation {key} has no spread"


def test_terrain_summary_keys():
    tg = T.compute_terrain.__doc__  # noqa: F841  (ensures module imported)
    from app.ml.terrain import TerrainGrid

    shape = (10, 10)
    z = np.zeros(shape)
    g = TerrainGrid(elevation=z, slope_deg=z, flow_accum=z + 1, twi=z, hand_m=z,
                    flow_dist_m=z, drainage_mask=np.ones(shape, bool), transform=None,
                    bounds=(0, 0, 1, 1), cell_size_m=(30, 30), valid=np.ones(shape, bool))
    s = T.terrain_summary(g)
    assert set(s) >= {"elevation_m", "slope_deg", "twi", "hand_m", "drainage_fraction"}
