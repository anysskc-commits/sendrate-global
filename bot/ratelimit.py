"""Small in-memory sliding-window rate limiter (no extra service or dependency)."""
from __future__ import annotations

import time
from collections import deque
from typing import Callable

WINDOW_SECONDS = 60.0
LIMITS = {
    "general": 20,  # any interaction, per user
    "costly": 6,    # interactions that call the rate API, per user
    "privacy": 5,   # /deletedata has its own budget so other traffic never blocks it
}
GLOBAL_LIMIT = 600  # all users together (not applied to "privacy")
MAX_TRACKED_KEYS = 10_000


class RateLimiter:
    def __init__(self, clock: Callable[[], float] = time.monotonic):
        self.clock = clock
        self._hits: dict[object, deque[float]] = {}
        self._warned: dict[int, float] = {}

    def _bucket(self, key: object, now: float) -> deque[float]:
        q = self._hits.setdefault(key, deque())
        while q and now - q[0] >= WINDOW_SECONDS:
            q.popleft()
        return q

    def _prune(self, now: float) -> None:
        if len(self._hits) > MAX_TRACKED_KEYS:
            self._hits = {k: q for k, q in self._hits.items() if q and now - q[-1] < WINDOW_SECONDS}
            self._warned = {k: t for k, t in self._warned.items() if now - t < WINDOW_SECONDS}

    def allow(self, user_id: int, kind: str = "general") -> bool:
        now = self.clock()
        self._prune(now)
        if kind == "privacy":
            checks = [((user_id, "privacy"), LIMITS["privacy"])]
        else:
            checks = [((user_id, "general"), LIMITS["general"]), ("global", GLOBAL_LIMIT)]
            if kind == "costly":
                checks.append(((user_id, "costly"), LIMITS["costly"]))
        buckets = [(self._bucket(key, now), limit) for key, limit in checks]
        if any(len(q) >= limit for q, limit in buckets):
            return False  # rejected requests do not extend the block
        for q, _ in buckets:
            q.append(now)
        return True

    def should_warn(self, user_id: int) -> bool:
        """True at most once per window, so the bot never answers a flood with a flood."""
        now = self.clock()
        last = self._warned.get(user_id)
        if last is not None and now - last < WINDOW_SECONDS:
            return False
        self._warned[user_id] = now
        return True
