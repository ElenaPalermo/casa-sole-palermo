"""A simple in-memory rate limiter (sliding window per client IP).

Enough for one container. With several servers it would move to Redis.
"""

import math
import threading
import time
from collections import deque
from collections.abc import Callable


class RateLimiter:
    def __init__(
        self,
        limit: int,
        window_seconds: float = 60.0,
        clock: Callable[[], float] = time.monotonic,  # injectable for tests
    ) -> None:
        self.limit = limit
        self.window = window_seconds
        self._clock = clock
        self._hits: dict[str, deque[float]] = {}
        self._lock = threading.Lock()  # FastAPI runs sync routes in a thread pool

    def check(self, key: str) -> float:
        """Register a request. Return 0 if allowed, else seconds to wait before retrying."""
        now = self._clock()
        with self._lock:
            hits = self._hits.setdefault(key, deque())
            while hits and hits[0] <= now - self.window:
                hits.popleft()
            if len(hits) >= self.limit:
                return max(hits[0] + self.window - now, 0.001)
            hits.append(now)
            self._forget_idle_clients(now)
            return 0.0

    def _forget_idle_clients(self, now: float) -> None:
        """Keep memory bounded: drop clients without recent requests."""
        if len(self._hits) < 1000:
            return
        idle = [k for k, h in self._hits.items() if not h or h[-1] <= now - self.window]
        for key in idle:
            del self._hits[key]

    @staticmethod
    def retry_after_header(wait_seconds: float) -> str:
        return str(max(1, math.ceil(wait_seconds)))
