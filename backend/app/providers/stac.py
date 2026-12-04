"""STAC search against Element 84's earth-search (AWS Open Data).

Sentinel-1 GRD and Sentinel-2 L2A are searched anonymously. Asset hrefs come back as
``s3://`` URIs; we rewrite them to the matching HTTPS virtual-hosted form so rasterio can
range-read them without AWS credentials.
"""
from __future__ import annotations

import logging
from dataclasses import dataclass

from app.providers.base import HttpProvider, ProviderError
from app.providers.source_registry import SOURCES

log = logging.getLogger(__name__)

S3_TO_HTTPS = {
    "sentinel-s1-l1c": "https://sentinel-s1-l1c.s3.amazonaws.com",
    "sentinel-cogs": "https://sentinel-cogs.s3.us-west-2.amazonaws.com",
}


def s3_to_https(uri: str) -> str:
    if not uri or not uri.startswith("s3://"):
        return uri
    bucket, _, key = uri[5:].partition("/")
    base = S3_TO_HTTPS.get(bucket)
    if base is None:
        base = f"https://{bucket}.s3.amazonaws.com"
    return f"{base}/{key}"


@dataclass
class Scene:
    id: str
    platform: str
    collection: str
    acquired_at: str
    bbox: list
    cloud_cover: float | None
    assets: dict
    properties: dict

    def asset_url(self, name: str) -> str | None:
        a = self.assets.get(name) or self.assets.get(name.upper()) or self.assets.get(name.lower())
        if not a:
            return None
        return s3_to_https(a.get("href", ""))

    def as_dict(self) -> dict:
        return {
            "id": self.id, "platform": self.platform, "collection": self.collection,
            "acquired_at": self.acquired_at, "bbox": self.bbox, "cloud_cover": self.cloud_cover,
            "assets": {k: s3_to_https(v.get("href", "")) for k, v in self.assets.items()},
            "properties": {k: v for k, v in self.properties.items()
                           if k in ("sar:polarizations", "sar:instrument_mode", "eo:cloud_cover",
                                    "platform", "constellation", "grid:code")},
        }


class StacProvider(HttpProvider):
    source_id = "sentinel1_grd"
    base_url = "https://earth-search.aws.element84.com/v1"
    default_ttl_s = 1800.0

    def describe(self) -> dict:
        return {"id": "stac_earth_search", "name": "Element 84 earth-search STAC",
                "collections": ["sentinel-1-grd", "sentinel-2-l2a"],
                "auth": "anonymous", "commercial_use": "Copernicus Sentinel data is free and open"}

    def _search(self, payload: dict) -> list[Scene]:
        self._guard_network()
        import httpx

        resp = httpx.post(f"{self.base_url}/search", json=payload,
                          timeout=self.settings.http_timeout_s,
                          headers={"User-Agent": "TerraPulse/0.1"})
        if resp.status_code >= 400:
            raise ProviderError("stac", f"STAC search failed: HTTP {resp.status_code} {resp.text[:180]}",
                                status=resp.status_code)
        out: list[Scene] = []
        for f in resp.json().get("features", []):
            props = f.get("properties") or {}
            coll = f.get("collection") or payload["collections"][0]
            platform = "sentinel-1" if "sentinel-1" in coll else "sentinel-2"
            out.append(Scene(
                id=f["id"], platform=platform, collection=coll,
                acquired_at=props.get("datetime") or props.get("start_datetime"),
                bbox=f.get("bbox", []),
                cloud_cover=props.get("eo:cloud_cover"),
                assets=f.get("assets") or {}, properties=props,
            ))
        return out

    def search_sentinel1(self, bbox: tuple[float, float, float, float], *,
                         start: str | None = None, end: str | None = None, limit: int = 12) -> list[Scene]:
        payload = {"collections": ["sentinel-1-grd"], "bbox": list(bbox), "limit": limit}
        if start and end:
            payload["datetime"] = f"{start}T00:00:00Z/{end}T23:59:59Z"
        scenes = self._search(payload)
        return sorted(scenes, key=lambda s: s.acquired_at or "", reverse=True)

    def search_sentinel2(self, bbox: tuple[float, float, float, float], *,
                         start: str | None = None, end: str | None = None,
                         max_cloud: float = 40.0, limit: int = 12) -> list[Scene]:
        payload = {"collections": ["sentinel-2-l2a"], "bbox": list(bbox), "limit": limit,
                   "query": {"eo:cloud_cover": {"lt": max_cloud}}}
        if start and end:
            payload["datetime"] = f"{start}T00:00:00Z/{end}T23:59:59Z"
        scenes = self._search(payload)
        return sorted(scenes, key=lambda s: (s.cloud_cover if s.cloud_cover is not None else 999))
