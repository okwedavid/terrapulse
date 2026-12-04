"""Provider adapter foundation: retries, caching, provenance envelopes, honest failures."""
from __future__ import annotations

import hashlib
import json
import logging
import time
from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import httpx

from app.config import get_settings
from app.providers.source_registry import SOURCES, DataSourceSpec

log = logging.getLogger(__name__)
USER_AGENT = "TerraPulse/0.1 (environmental intelligence research; +https://github.com/okwedavid/terrapulse)"


class ProviderError(RuntimeError):
    """Raised when a live provider cannot fulfil a request. Never silently degraded."""

    def __init__(self, source: str, message: str, *, status: int | None = None):
        super().__init__(f"[{source}] {message}")
        self.source = source
        self.status = status


@dataclass
class Provenance:
    source_id: str
    source_name: str
    licence: str
    attribution: str
    accessed_at: str
    data_mode: str = "real"
    kind: str = "observed"
    processing: list[str] = field(default_factory=list)
    extra: dict[str, Any] = field(default_factory=dict)

    def as_dict(self) -> dict:
        d = {
            "source_id": self.source_id,
            "source_name": self.source_name,
            "licence": self.licence,
            "attribution": self.attribution,
            "accessed_at": self.accessed_at,
            "data_mode": self.data_mode,
            "kind": self.kind,
            "processing": self.processing,
        }
        if self.extra:
            d["extra"] = self.extra
        return d

    def step(self, description: str) -> Provenance:
        self.processing.append(description)
        return self


def provenance_for(source_id: str, *, kind: str = "observed", data_mode: str = "real") -> Provenance:
    spec: DataSourceSpec = SOURCES.get(source_id) or SOURCES["incoming_unknown"]
    return Provenance(
        source_id=spec.id,
        source_name=spec.name,
        licence=spec.licence,
        attribution=spec.attribution,
        accessed_at=datetime.now(timezone.utc).isoformat(),
        kind=kind,
        data_mode=data_mode,
    )


class ResponseCache:
    """Small on-disk JSON cache so we respect upstream rate limits (esp. Nominatim 1 req/s)."""

    def __init__(self, directory: str | Path):
        self.dir = Path(directory)
        self.dir.mkdir(parents=True, exist_ok=True)

    def _path(self, key: str) -> Path:
        digest = hashlib.sha256(key.encode()).hexdigest()[:32]
        return self.dir / f"{digest}.json"

    def get(self, key: str, ttl_s: float) -> Any | None:
        p = self._path(key)
        if not p.exists():
            return None
        try:
            blob = json.loads(p.read_text())
        except (json.JSONDecodeError, OSError):
            return None
        if time.time() - blob.get("_cached_at", 0) > ttl_s:
            return None
        return blob.get("value")

    def set(self, key: str, value: Any) -> None:
        p = self._path(key)
        try:
            p.write_text(json.dumps({"_cached_at": time.time(), "key": key, "value": value}))
        except OSError as exc:  # pragma: no cover
            log.warning("cache write failed: %s", exc)


class HttpProvider(ABC):
    """Base class for REST providers with retry/backoff and explicit failure."""

    source_id: str = "incoming_unknown"
    base_url: str = ""
    default_ttl_s: float = 3600.0

    def __init__(self, client: httpx.Client | None = None, cache: ResponseCache | None = None):
        settings = get_settings()
        self.settings = settings
        self._client = client
        self.cache = cache or ResponseCache(Path(settings.cache_dir) / self.source_id)
        self.last_latency_ms: float | None = None

    # -- plumbing -------------------------------------------------------
    @property
    def client(self) -> httpx.Client:
        if self._client is None:
            self._client = httpx.Client(
                timeout=self.settings.http_timeout_s,
                headers={"User-Agent": USER_AGENT, "Accept": "application/json"},
                follow_redirects=True,
            )
        return self._client

    def close(self) -> None:
        if self._client is not None:
            self._client.close()
            self._client = None

    def _guard_network(self) -> None:
        if not self.settings.allow_network:
            raise ProviderError(self.source_id, "network access disabled (TERP_ALLOW_NETWORK=0)")

    def get_json(self, path: str, params: dict | None = None, *, ttl_s: float | None = None,
                 use_cache: bool = True) -> tuple[Any, bool]:
        """Return (payload, from_cache). Raises ProviderError after exhausting retries."""
        cache_key = f"{self.base_url}{path}?{json.dumps(params or {}, sort_keys=True)}"
        ttl = self.default_ttl_s if ttl_s is None else ttl_s
        if use_cache and ttl > 0:
            cached = self.cache.get(cache_key, ttl)
            if cached is not None:
                return cached, True
        self._guard_network()

        last_exc: Exception | None = None
        for attempt in range(1, max(1, self.settings.http_retries) + 1):
            started = time.perf_counter()
            try:
                resp = self.client.get(f"{self.base_url}{path}", params=params)
                self.last_latency_ms = (time.perf_counter() - started) * 1000
                if resp.status_code == 429:
                    raise ProviderError(self.source_id, "rate limited by provider", status=429)
                if resp.status_code >= 400:
                    raise ProviderError(
                        self.source_id, f"HTTP {resp.status_code}: {resp.text[:200]}", status=resp.status_code
                    )
                payload = resp.json()
                if use_cache and ttl > 0:
                    self.cache.set(cache_key, payload)
                return payload, False
            except (httpx.HTTPError, ProviderError, json.JSONDecodeError) as exc:
                last_exc = exc
                if isinstance(exc, ProviderError) and exc.status in (400, 404):
                    raise
                if attempt < self.settings.http_retries:
                    time.sleep(min(2 ** attempt * 0.25, 4))
        raise ProviderError(self.source_id, f"request failed after retries: {last_exc}")

    @abstractmethod
    def describe(self) -> dict:
        """Machine-readable capability description shown in the UI provenance panel."""
