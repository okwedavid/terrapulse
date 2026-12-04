"""Geocoding via OpenStreetMap Nominatim.

Nominatim's usage policy caps the public endpoint at 1 request/second and requires an
identifying User-Agent. We enforce a minimum interval between calls and cache aggressively.
For any real deployment, self-host Nominatim or use a commercial geocoder - documented in
docs/DATASETS.md and surfaced in the Settings provenance panel.
"""
from __future__ import annotations

import logging
import threading
import time

import httpx

from app.services.cache import geocode_cache

log = logging.getLogger(__name__)

USER_AGENT = "TerraPulse/0.1 (environmental intelligence; contact via repository)"
MIN_INTERVAL_S = 1.1
_last_call = 0.0
_lock = threading.Lock()

# Nigeria bounding box, used to bias and to flag results outside the initial focus area
NIGERIA_BBOX = (2.6, 4.2, 14.7, 13.9)


class GeocodeError(RuntimeError):
    pass


def _throttle() -> None:
    global _last_call
    with _lock:
        wait = MIN_INTERVAL_S - (time.time() - _last_call)
        if wait > 0:
            time.sleep(wait)
        _last_call = time.time()


def _request(params: dict) -> list[dict]:
    key = "nominatim:" + str(sorted(params.items()))[:300]
    cached = geocode_cache.get(key)
    if cached is not None:
        return cached
    _throttle()
    try:
        r = httpx.get("https://nominatim.openstreetmap.org/search", params={**params, "format": "jsonv2"},
                      headers={"User-Agent": USER_AGENT}, timeout=20)
        r.raise_for_status()
        data = r.json()
    except Exception as exc:
        raise GeocodeError(f"geocoder unavailable: {exc}") from exc
    geocode_cache.set(key, data)
    return data


def search(query: str, limit: int = 8, country: str | None = "ng") -> list[dict]:
    """Forward geocode. Returns normalised result dicts."""
    if not query or len(query.strip()) < 2:
        return []
    params = {"q": query.strip(), "limit": limit, "addressdetails": 1, "dedupe": 1}
    if country:
        params["countrycodes"] = country
    rows = _request(params)
    out = []
    for r in rows:
        lat, lon = float(r["lat"]), float(r["lon"])
        out.append({
            "display_name": r.get("display_name"),
            "name": (r.get("name") or (r.get("display_name") or "").split(",")[0]),
            "latitude": lat, "longitude": lon,
            "type": r.get("type"), "category": r.get("class"),
            "importance": r.get("importance"),
            "bbox": [float(x) for x in r.get("boundingbox", [])][::-1] if r.get("boundingbox") else None,
            "in_nigeria": (NIGERIA_BBOX[0] <= lon <= NIGERIA_BBOX[2]
                           and NIGERIA_BBOX[1] <= lat <= NIGERIA_BBOX[3]),
            "source": "nominatim_osm",
        })
    return out


def reverse(lat: float, lon: float) -> dict:
    key = f"nominatim:reverse:{round(lat,5)},{round(lon,5)}"
    cached = geocode_cache.get(key)
    if cached is not None:
        return cached
    _throttle()
    try:
        r = httpx.get("https://nominatim.openstreetmap.org/reverse",
                      params={"lat": lat, "lon": lon, "format": "jsonv2", "zoom": 14, "addressdetails": 1},
                      headers={"User-Agent": USER_AGENT}, timeout=20)
        r.raise_for_status()
        d = r.json()
    except Exception as exc:
        raise GeocodeError(f"reverse geocoder unavailable: {exc}") from exc
    addr = d.get("address") or {}
    out = {
        "display_name": d.get("display_name"),
        "state": addr.get("state"),
        "lga": addr.get("county") or addr.get("city_district"),
        "town": addr.get("town") or addr.get("village") or addr.get("city") or addr.get("suburb"),
        "country": addr.get("country"),
        "source": "nominatim_osm",
    }
    geocode_cache.set(key, out)
    return out
