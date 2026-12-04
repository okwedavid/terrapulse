"""Live provider tests. These hit real APIs and are skipped when TERP_ALLOW_NETWORK=0.

They assert *contract shape and physical plausibility*, never specific values: pinning
today's rainfall figure would produce a test that fails tomorrow for no code reason.
"""
from __future__ import annotations

import pytest

from app.config import get_settings

pytestmark = pytest.mark.integration

requires_network = pytest.mark.skipif(
    not get_settings().allow_network, reason="TERP_ALLOW_NETWORK=0")


class TestRasters:
    @requires_network
    def test_copernicus_dem_returns_plausible_elevation(self):
        from app.providers.raster import elevation_at

        # Port Harcourt is a low-lying delta city: metres, not hundreds of metres
        e = elevation_at(4.7770, 6.9980)
        assert -5 <= e["elevation_m"] <= 100
        assert e["relief_m"] >= 0
        assert 0 < e["valid_fraction"] <= 1.0

    @requires_network
    def test_worldcover_classes_are_known(self):
        from app.providers.raster import WORLDCOVER_CLASSES, landcover_at

        lc = landcover_at(4.7770, 6.9980)
        assert lc["dominant_class"] in WORLDCOVER_CLASSES
        assert 0 < lc["dominant_fraction"] <= 1.0
        assert abs(sum(c["fraction"] for c in lc["composition"]) - 1.0) < 0.05


class TestWeather:
    @requires_network
    def test_era5_history_shape(self):
        from app.providers.openmeteo import HistoricalRainfallProvider

        d = HistoricalRainfallProvider().daily(4.777, 6.998, days_back=10)
        assert d["n_days"] >= 5
        assert d["total_mm"] >= 0
        assert len(d["precip_mm_daily"]) == d["n_days"]
        # precipitation cannot be negative
        assert all(p >= 0 for _, p in d["precip_mm_daily"])

    @requires_network
    def test_forecast_horizon(self):
        from app.providers.openmeteo import ForecastProvider

        f = ForecastProvider().precipitation_outlook(4.777, 6.998, 48)
        assert f["horizon_hours"] > 0
        assert 0 <= f["max_probability_pct"] <= 100
        assert f["next_72h_mm"] >= f["next_24h_mm"] - 1e-6

    @requires_network
    def test_glofas_returns_series_or_clearly_fails(self):
        from app.providers.base import ProviderError
        from app.providers.openmeteo import RiverDischargeProvider

        try:
            d = RiverDischargeProvider().discharge(7.8020, 6.7420)  # Lokoja confluence
        except ProviderError:
            pytest.skip("point outside the GloFAS river network")
        assert d["history"] or d["forecast"]
        if d["latest_m3s"] is not None:
            assert d["latest_m3s"] >= 0


class TestSoil:
    @requires_network
    def test_missing_coverage_is_reported_not_invented(self):
        """SoilGrids genuinely has no value at Port Harcourt; that must be visible."""
        from app.providers.soilgrids import SoilProvider

        p = SoilProvider().profile(4.7770, 6.9980)
        assert "properties" in p
        clay = (p["properties"].get("clay") or {}).get("value")
        if clay is None:
            assert "texture_class" not in p, "must not synthesise a texture class from null values"
        else:
            assert p["clay_pct"] >= 0


class TestSTAC:
    @requires_network
    def test_sentinel1_search_and_https_rewrite(self):
        from app.providers.stac import StacProvider

        scenes = StacProvider().search_sentinel1((6.6, 4.5, 7.2, 5.0), limit=3)
        assert scenes, "expected Sentinel-1 coverage over the Niger Delta"
        url = scenes[0].asset_url("vv")
        assert url and url.startswith("https://"), "s3:// hrefs must be rewritten for HTTPS reads"


class TestAssessmentFusion:
    @requires_network
    def test_assessment_marks_failures_honestly(self):
        from app.services.assessment import assess

        a = assess(4.7770, 6.9980)
        assert 0 <= a["data_quality"]["indicators_ok"] <= len(a["indicators"])
        for ind in a["indicators"]:
            assert ind["kind"] in ("observed", "reanalysis", "forecast", "predicted",
                                   "simulated", "reported")
            assert ind["provenance"]["licence"]
            if ind["status"] == "unavailable":
                assert ind["value"] is None, "an unavailable indicator must not carry a value"
                assert ind["error"]
        # the nowcast must expose its own components for audit
        if a["nowcast"]["value"] is not None:
            assert a["nowcast"]["components"]
