"""Optional Redis / Upstash REST caching module for Falcon Logistics.

Configured exclusively via environment variables (`UPSTASH_REDIS_REST_URL` +
`UPSTASH_REDIS_REST_TOKEN`, or `REDIS_URL`). When neither is configured, the cache
cleanly operates in disabled mode and reports `backend="none"` without mocking
or fabricating cache hits.
"""

from __future__ import annotations

import json
import os
import urllib.error
import urllib.parse
import urllib.request
from typing import Any

try:
    import redis as _redis_pkg  # type: ignore[import-not-found]
except ImportError:  # pragma: no cover — optional dependency when using Upstash REST or disabled cache
    _redis_pkg = None


class CacheBackend:
    """Thin read-through JSON cache wrapper with prefix invalidation."""

    def __init__(self) -> None:
        self.upstash_url = os.environ.get("UPSTASH_REDIS_REST_URL", "").strip().rstrip("/")
        self.upstash_token = os.environ.get("UPSTASH_REDIS_REST_TOKEN", "").strip()
        self.redis_url = os.environ.get("REDIS_URL", "").strip()
        self._redis_client: Any = None
        self.backend = "none"
        self.enabled = False

        if self.upstash_url and self.upstash_token:
            self.backend = "upstash"
            self.enabled = True
        elif self.redis_url and _redis_pkg is not None:
            try:
                self._redis_client = _redis_pkg.from_url(
                    self.redis_url,
                    decode_responses=True,
                    socket_connect_timeout=1.5,
                    socket_timeout=1.5,
                )
                self.backend = "redis"
                self.enabled = True
            except Exception:
                self._redis_client = None

    def status(self) -> dict[str, Any]:
        return {
            "enabled": self.enabled,
            "backend": self.backend,
        }

    def _upstash_cmd(self, *parts: Any) -> Any:
        if not (self.upstash_url and self.upstash_token):
            return None
        req = urllib.request.Request(
            f"{self.upstash_url}",
            data=json.dumps(list(parts)).encode("utf-8"),
            headers={
                "Authorization": f"Bearer {self.upstash_token}",
                "Content-Type": "application/json",
            },
            method="POST",
        )
        try:
            with urllib.request.urlopen(req, timeout=2.0) as resp:
                payload = json.loads(resp.read().decode("utf-8"))
                return payload.get("result")
        except Exception:
            return None

    def get_json(self, key: str) -> Any | None:
        if not self.enabled:
            return None
        try:
            raw: str | None = None
            if self.backend == "upstash":
                res = self._upstash_cmd("GET", key)
                raw = res if isinstance(res, str) else None
            elif self.backend == "redis" and self._redis_client is not None:
                res = self._redis_client.get(key)
                raw = res if isinstance(res, str) else None
            return json.loads(raw) if raw else None
        except Exception:
            return None

    def set_json(self, key: str, value: Any, ttl_seconds: int = 120) -> bool:
        if not self.enabled:
            return False
        try:
            raw = json.dumps(value, separators=(",", ":"))
            ttl = max(5, int(ttl_seconds))
            if self.backend == "upstash":
                return self._upstash_cmd("SET", key, raw, "EX", ttl) == "OK"
            if self.backend == "redis" and self._redis_client is not None:
                return bool(self._redis_client.set(key, raw, ex=ttl))
        except Exception:
            pass
        return False

    def delete(self, *keys: str) -> None:
        clean_keys = [k for k in keys if k]
        if not self.enabled or not clean_keys:
            return
        try:
            if self.backend == "upstash":
                self._upstash_cmd("DEL", *clean_keys)
            elif self.backend == "redis" and self._redis_client is not None:
                self._redis_client.delete(*clean_keys)
        except Exception:
            pass

    def delete_prefix(self, prefix: str) -> None:
        if not self.enabled or not prefix:
            return
        try:
            pattern = f"{prefix}*"
            if self.backend == "upstash":
                keys = self._upstash_cmd("KEYS", pattern)
                if isinstance(keys, list) and keys:
                    self._upstash_cmd("DEL", *keys[:200])
            elif self.backend == "redis" and self._redis_client is not None:
                batch = list(self._redis_client.scan_iter(match=pattern, count=100))
                if batch:
                    self._redis_client.delete(*batch)
        except Exception:
            pass
