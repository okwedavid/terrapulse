"""SoilGrids 2.0 point queries (ISRIC), CC BY 4.0."""
from __future__ import annotations

import httpx

from app.providers.base import HttpProvider, ProviderError
from app.providers.source_registry import SOURCES

PROPS = ["clay", "sand", "silt", "soc", "bdod", "cfvo"]


class SoilProvider(HttpProvider):
    source_id = "soilgrids_v2"
    base_url = "https://rest.isric.org"
    default_ttl_s = 86400 * 30

    def describe(self) -> dict:
        spec = SOURCES[self.source_id]
        return {"id": spec.id, "name": spec.name, "kind": "modelled", "resolution": spec.spatial_resolution}

    def profile(self, lat: float, lon: float) -> dict:
        out: dict = {"properties": {}, "from_cache": False}
        for prop in PROPS:
            payload, cached = self.get_json(
                "/soilgrids/v2.0/properties/query",
                {"lon": round(lon, 4), "lat": round(lat, 4), "property": prop, "depth": "0-5cm", "value": "mean"},
                ttl_s=self.default_ttl_s,
            )
            out["from_cache"] = out["from_cache"] or cached
            try:
                layer = payload["properties"]["layers"][0]
                mean = layer["depths"][0]["values"]["mean"]
                out["properties"][prop] = {
                    "value": mean,
                    "unit": layer.get("unit_measure", {}).get("mapped_units"),
                }
            except (KeyError, IndexError, TypeError):
                out["properties"][prop] = None
        clay = (out["properties"].get("clay") or {}).get("value")
        sand = (out["properties"].get("sand") or {}).get("value")
        if clay is not None and sand is not None:
            # SoilGrids returns clay/sand in g/kg (x10 of percent on the mapped value)
            clay_pct = clay / 10.0 if clay > 100 else clay
            sand_pct = sand / 10.0 if sand > 100 else sand
            out["clay_pct"] = round(clay_pct, 1)
            out["sand_pct"] = round(sand_pct, 1)
            out["texture_class"] = _texture_class(clay_pct, sand_pct)
            out["runoff_class"] = _runoff(clay_pct, sand_pct)
        out["note"] = "SoilGrids is a 250 m prediction surface, not a field measurement."
        return out


def _texture_class(clay: float, sand: float) -> str:
    silt = max(0.0, 100.0 - clay - sand)
    if clay >= 40:
        return "Clay"
    if clay >= 27 and sand <= 45:
        return "Clay loam"
    if sand >= 70:
        return "Sandy"
    if silt >= 50:
        return "Silt loam"
    return "Loam"


def _runoff(clay: float, sand: float) -> str:
    """Crude infiltration proxy: high clay/silt = poor drainage = more runoff."""
    score = clay * 1.2 + (100 - sand) * 0.5
    if score >= 80:
        return "very_high"
    if score >= 60:
        return "high"
    if score >= 40:
        return "moderate"
    return "low"
