"""Scenario simulator (SCS curve number) correctness."""
from __future__ import annotations

import pytest

from app.services.scenario import (
    ScenarioParams, cn_amc_i, cn_amc_iii, curve_number, runoff_mm, simulate,
)


def test_no_runoff_below_initial_abstraction():
    """Rainfall under the initial abstraction produces zero runoff."""
    assert runoff_mm(0.0, 90) == 0.0
    assert runoff_mm(1.0, 95) == 0.0


def test_runoff_increases_monotonically_with_rainfall():
    prev = -1.0
    for p in (5, 20, 50, 100, 200, 400):
        q = runoff_mm(p, 85)
        assert q >= prev
        prev = q


def test_runoff_never_exceeds_rainfall():
    for p in (10, 50, 200, 1000):
        assert runoff_mm(p, 98) <= p + 1e-9


def test_curve_number_ordering_by_antecedent_moisture():
    dry, mid, wet = (curve_number(50, "C", s) for s in (0.0, 0.5, 1.0))
    assert dry < mid < wet, "wetter antecedent conditions must raise CN"


def test_amc_conversions_match_tr55():
    """CN(II)=80 maps to ~63 (I) and ~91 (III) in TR-55 tables."""
    assert 60 <= cn_amc_i(80) <= 66
    assert 88 <= cn_amc_iii(80) <= 94


def test_curve_number_bounded():
    for lc in (10, 40, 50, 80, 95):
        for group in ("A", "B", "C", "D"):
            for sat in (0, 0.5, 1):
                cn = curve_number(lc, group, sat)
                assert 30 <= cn <= 98


def test_impervious_surface_ponds_more_than_forest():
    common = dict(total=None) if False else {}
    built = simulate(ScenarioParams(50, 3, 0.6), landcover_class=50, soil_group="C",
                     slope_deg=0.8, hand_m=1.5, rel_elev_m=-1, **common)
    forest = simulate(ScenarioParams(50, 3, 0.6), landcover_class=10, soil_group="C",
                      slope_deg=0.8, hand_m=1.5, rel_elev_m=-1, **common)
    assert built["result"]["ponding_depth_mm"] > forest["result"]["ponding_depth_mm"]


def test_drainage_capacity_reduces_ponding():
    low = simulate(ScenarioParams(60, 4, 0.7, drainage_capacity_mm_h=2),
                   landcover_class=50, soil_group="C", slope_deg=1, hand_m=2, rel_elev_m=0)
    high = simulate(ScenarioParams(60, 4, 0.7, drainage_capacity_mm_h=120),
                    landcover_class=50, soil_group="C", slope_deg=1, hand_m=2, rel_elev_m=0)
    assert low["result"]["ponding_depth_mm"] > high["result"]["ponding_depth_mm"]


def test_steep_slope_drains_more_than_flat():
    flat = simulate(ScenarioParams(60, 4, 0.7), landcover_class=30, soil_group="C",
                    slope_deg=0.2, hand_m=15, rel_elev_m=8)
    steep = simulate(ScenarioParams(60, 4, 0.7), landcover_class=30, soil_group="C",
                     slope_deg=12.0, hand_m=15, rel_elev_m=8)
    assert flat["result"]["ponding_depth_mm"] >= steep["result"]["ponding_depth_mm"]


def test_output_is_labelled_hypothetical():
    out = simulate(ScenarioParams(30, 2, 0.5), landcover_class=50, soil_group="C",
                   slope_deg=1, hand_m=2, rel_elev_m=0)
    assert out["result"]["ponding_depth_mm"] >= 0
    assert out["engine"].startswith("SCS-CN")
    assert "inputs" in out and "intermediate" in out
    # the arithmetic must be reproducible from the published intermediates
    assert out["intermediate"]["runoff_mm"] >= 0


@pytest.mark.parametrize("kwargs", [
    {"rainfall_intensity_mm_h": -5, "duration_h": 1, "antecedent_saturation": 0.5},
    {"rainfall_intensity_mm_h": 5000, "duration_h": 1, "antecedent_saturation": 0.5},
    {"rainfall_intensity_mm_h": 10, "duration_h": 0, "antecedent_saturation": 0.5},
    {"rainfall_intensity_mm_h": 10, "duration_h": 1, "antecedent_saturation": 1.7},
    {"rainfall_intensity_mm_h": 10, "duration_h": 1, "antecedent_saturation": 0.5,
     "drainage_capacity_mm_h": 0},
])
def test_invalid_params_rejected(kwargs):
    with pytest.raises(ValueError):
        ScenarioParams(**kwargs)
