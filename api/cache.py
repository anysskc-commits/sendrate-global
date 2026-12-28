"""Thread-safe TTL cache, per-source rate limiter, and resilient HTTP client."""
from __future__ import annotations

import json
import ssl
import threading
import time
from typing import Any, Callable, Dict, Optional, Tuple
import urllib.error
import urllib.request


USER_AGENT = "SendRateGlobal/1.0 (+https://anysskc-commits.github.io/sendrate-global/)"


class TTLCache:
    """In-memory thread-safe TTL cache with stale-on-error support."""

    def __init__(self, max_entries: int = 512) -> None:
        self._lock = threading.Lock()
        self._store: Dict[str, Tuple[float, float, Any]] = {}
        self._max_entries = max_entries

    def get(self, key: str, allow_stale: bool = False) -> Tuple[Optional[Any], bool, Optional[float]]:
        """Return (value, is_stale, stored_at) or (None, False, None)."""
        now = time.time()
        with self._lock:
            entry = self._store.get(key)
            if not entry:
                return None, False, None
            expires_at, stored_at, value = entry
            if now <= expires_at:
                return value, False, stored_at
            if allow_stale:
                return value, True, stored_at
            return None, False, None

    def set(self, key: str, value: Any, ttl_seconds: float) -> float:
        now = time.time()
        with self._lock:
            if len(self._store) >= self._max_entries and key not in self._store:
                oldest = min(self._store.items(), key=lambda kv: kv[1][1])[0]
                self._store.pop(oldest, None)
            self._store[key] = (now + max(1.0, float(ttl_seconds)), now, value)
        return now

    def clear(self) -> None:
        with self._lock:
            self._store.clear()


class SourceRateLimiter:
    """Per-source minimum-interval rate limiter to avoid upstream 429s."""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._last_call: Dict[str, float] = {}

    def allow(self, source_id: str, min_interval_seconds: float) -> bool:
        if min_interval_seconds <= 0:
            return True
        now = time.monotonic()
        with self._lock:
            last = self._last_call.get(source_id)
            if last is not None and (now - last) < min_interval_seconds:
                return False
            self._last_call[source_id] = now
            return True

    def reset(self) -> None:
        with self._lock:
            self._last_call.clear()


class UpstreamHTTPError(Exception):
    def __init__(self, status: int, message: str) -> None:
        super().__init__(message)
        self.status = status


def fetch_url_with_retry(
    url: str,
    *,
    headers: Optional[Dict[str, str]] = None,
    timeout: float = 8.0,
    max_retries: int = 2,
    backoff_base: float = 0.4,
    opener: Optional[Callable[[urllib.request.Request, float], Tuple[int, bytes]]] = None,
) -> Tuple[int, bytes]:
    """Fetch a URL over HTTPS with bounded retries and exponential backoff."""
    req_headers = {
        "User-Agent": USER_AGENT,
        "Accept": "application/json, application/xml, text/xml, text/plain, */*",
    }
    if headers:
        req_headers.update(headers)

    ctx = ssl.create_default_context()
    last_err: Optional[Exception] = None

    for attempt in range(max_retries + 1):
        req = urllib.request.Request(url, headers=req_headers, method="GET")
        try:
            if opener is not None:
                status, body = opener(req, timeout)
            else:
                with urllib.request.urlopen(req, timeout=timeout, context=ctx) as resp:
                    status = int(getattr(resp, "status", 200))
                    body = resp.read(2_000_000)
            if status == 429:
                raise UpstreamHTTPError(429, "Upstream rate limit (HTTP 429)")
            if status >= 500:
                raise UpstreamHTTPError(status, f"Upstream server error (HTTP {status})")
            if status >= 400:
                raise UpstreamHTTPError(status, f"Upstream client error (HTTP {status})")
            return status, body
        except urllib.error.HTTPError as exc:
            last_err = UpstreamHTTPError(exc.code, f"HTTP {exc.code}: {exc.reason}")
            if exc.code in (400, 401, 403, 404, 429):
                raise last_err from exc
        except UpstreamHTTPError as exc:
            last_err = exc
            if exc.status in (400, 401, 403, 404, 429):
                raise
        except Exception as exc:
            last_err = exc

        if attempt < max_retries:
            time.sleep(backoff_base * (2 ** attempt))

    if last_err is not None:
        raise last_err
    raise RuntimeError("Unknown upstream fetch error")


def fetch_json_with_retry(url: str, **kwargs: Any) -> Any:
    _, body = fetch_url_with_retry(url, **kwargs)
    return json.loads(body.decode("utf-8"))
