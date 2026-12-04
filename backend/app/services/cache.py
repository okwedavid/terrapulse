"""Small TTL cache. Uses Redis when configured, otherwise a process-local dict."""
from __future__ import annotations

import json
import time
from threading import Lock
from typing import Any

from app.config import get_settings


class TtlCache:
    def __init__(self, ttl_s: float = 300.0, max_items: int = 512):
        self.ttl_s = ttl_s
        self.max_items = max_items
        self._store: dict[str, tuple[float, Any]] = {}
        self._lock = Lock()
        self._redis = None
        url = get_settings().redis_url
        if url:
            try:  # pragma: no cover - optional dependency
                import redis

                self._redis = redis.from_url(url, decode_responses=True)
                self._redis.ping()
            except Exception:
                self._redis = None

    def get(self, key: str) -> Any | None:
        if self._redis is not None:  # pragma: no cover
            try:
                raw = self._redis.get(key)
                return json.loads(raw) if raw else None
            except Exception:
                pass
        with self._lock:
            hit = self._store.get(key)
            if not hit:
                return None
            ts, val = hit
            if time.time() - ts > self.ttl_s:
                self._store.pop(key, None)
                return None
            return val

    def set(self, key: str, value: Any) -> None:
        if self._redis is not None:  # pragma: no cover
            try:
                self._redis.setex(key, int(self.ttl_s), json.dumps(value))
                return
            except Exception:
                pass
        with self._lock:
            if len(self._store) >= self.max_items:
                oldest = min(self._store.items(), key=lambda kv: kv[1][0])[0]
                self._store.pop(oldest, None)
            self._store[key] = (time.time(), value)

    def clear(self) -> None:
        with self._lock:
            self._store.clear()


assessment_cache = TtlCache(ttl_s=300.0)
geocode_cache = TtlCache(ttl_s=86400.0, max_items=2048)
