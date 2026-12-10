"""Fixed-window rate limiting.

Used for staff logins (per username and per client IP) and to slow repeated
challenge requests. This class is the per-process default; the backend swaps in a
database-backed limiter with the same interface (see ``security/README.md``).
"""

from __future__ import annotations

import math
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

    def retry_after(self, key: str) -> int:
        """Seconds until ``key``'s current window ends (0 if no live window)."""
        with self._lock:
            window_start, _ = self._counters.get(key, (0.0, 0))
            remaining = window_start + self._window - self._clock()
        return max(1, math.ceil(remaining)) if remaining > 0 else 0

    def _error(self, key: str) -> RateLimitError:
        retry_after = self.retry_after(key) or math.ceil(self._window)
        error = RateLimitError(f"Too many attempts; retry in {retry_after} seconds")
        error.retry_after = retry_after
        return error

    def check(self, key: str) -> None:
        """Raise if ``key`` has used its whole budget, WITHOUT counting anything.

        Used for logins: only failures are counted (``hit``), so a successful
        login never consumes the budget (E3-3).
        """
        if self.attempts(key) >= self._limit:
            raise self._error(key)

    def hit(self, key: str) -> float:
        """Count one attempt; raise once the key exceeds its budget.

        Returns the start of the window the attempt was counted in, so that a
        later ``refund`` can be tied to that exact window. Callers may ignore it.
        """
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
            raise self._error(key)
        return window_start

    def refund(self, key: str, window_start: float | None = None) -> None:
        """Give back one unit reserved by ``hit`` (e.g. after a successful login).

        Never goes below 0; no effect on an unknown key or an expired window,
        and the window start is kept (refunding never extends nor clears it).
        With ``window_start`` (the value returned by ``hit``), nothing happens
        if the key's current window is a newer one: a unit is only refunded to
        the window that reserved it.
        """
        now = self._clock()
        with self._lock:
            entry = self._counters.get(key)
            if entry is None:
                return
            current_start, count = entry
            if now - current_start >= self._window or count <= 0:
                return
            if window_start is not None and window_start != current_start:
                return
            self._counters[key] = (current_start, count - 1)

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
