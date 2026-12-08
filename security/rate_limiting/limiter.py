"""Fixed-window rate limiting.

Used for staff logins (per username and per client IP) and to slow repeated
challenge requests. State is per process; a multi-replica deployment must move
the counters to a shared store, as documented in ``security/README.md``.
"""

from __future__ import annotations

import threading
import time
from collections.abc import Callable

from security.errors import RateLimitError


class RateLimiter:
    def __init__(
        self,
        *,
        limit: int,
        window_seconds: float,
        clock: Callable[[], float] = time.monotonic,
    ) -> None:
        if limit <= 0 or window_seconds <= 0:
            raise ValueError("limit and window_seconds must be positive")
        self._limit = limit
        self._window = float(window_seconds)
        self._clock = clock
        self._counters: dict[str, tuple[float, int]] = {}
        self._lock = threading.Lock()

    def attempts(self, key: str) -> int:
        with self._lock:
            window_start, count = self._counters.get(key, (0.0, 0))
            if self._clock() - window_start >= self._window:
                return 0
            return count

    def hit(self, key: str) -> None:
        """Count one attempt; raise once the key exceeds its budget."""
        now = self._clock()
        with self._lock:
            window_start, count = self._counters.get(key, (now, 0))
            if now - window_start >= self._window:
                window_start, count = now, 0
            count += 1
            self._counters[key] = (window_start, count)
            if len(self._counters) > 10_000:
                self._prune(now)
            if count > self._limit:
                raise RateLimitError(
                    f"Too many attempts; retry in {int(self._window)} seconds"
                )

    def reset(self, key: str | None = None) -> None:
        with self._lock:
            if key is None:
                self._counters.clear()
            else:
                self._counters.pop(key, None)

    def _prune(self, now: float) -> None:
        stale = [
            key for key, (start, _) in self._counters.items()
            if now - start >= self._window
        ]
        for key in stale:
            del self._counters[key]
