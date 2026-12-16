"""Small in-process rate limiter for LLM/embedding-heavy endpoints.

This is a demo/local protection only: state is per process and resets on
restart. A public deployment needs a shared limiter (API gateway or Redis).
"""

from __future__ import annotations

import threading
import time
from collections import deque
from dataclasses import dataclass
from typing import Callable


@dataclass(frozen=True)
class RateLimitResult:
    allowed: bool
    remaining: int
    retry_after_seconds: float


class SlidingWindowRateLimiter:
    """Allow at most ``limit_per_minute`` requests per key in a moving window."""

    def __init__(
        self,
        *,
        limit_per_minute: int = 30,
        window_seconds: float = 60.0,
        max_keys: int = 10_000,
        clock: Callable[[], float] = time.monotonic,
    ) -> None:
        self.limit_per_minute = max(0, int(limit_per_minute))
        self.window_seconds = max(0.001, float(window_seconds))
        self.max_keys = max(1, int(max_keys))
        self._clock = clock
        self._lock = threading.Lock()
        self._events: dict[tuple[str, str], deque[float]] = {}

    def check(self, endpoint: str, identity: str) -> RateLimitResult:
        now = self._clock()
        cutoff = now - self.window_seconds
        limit = self.limit_per_minute
        key = (endpoint, identity)
        with self._lock:
            if limit <= 0:
                return RateLimitResult(True, 0, 0.0)
            if len(self._events) >= self.max_keys:
                self._prune(cutoff)
                if len(self._events) >= self.max_keys:
                    oldest = next(iter(self._events), None)
                    if oldest is not None:
                        self._events.pop(oldest, None)
            events = self._events.setdefault(key, deque())
            while events and events[0] <= cutoff:
                events.popleft()
            if len(events) >= limit:
                oldest_event = events[0]
                retry_after = max(0.0, self.window_seconds - (now - oldest_event))
                return RateLimitResult(False, 0, retry_after)
            events.append(now)
            return RateLimitResult(True, max(0, limit - len(events)), 0.0)

    def _prune(self, cutoff: float) -> None:
        expired = [
            key for key, events in self._events.items() if not events or events[-1] <= cutoff
        ]
        for key in expired:
            self._events.pop(key, None)
