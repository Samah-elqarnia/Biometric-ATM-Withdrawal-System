"""Single-use nonce memory.

A nonce is accepted once per scope and forgotten after its TTL, so a captured
request cannot be replayed. This class is the per-process default; the backend swaps in a
database-backed store with the same interface (see ``security/README.md``).
"""

from __future__ import annotations

import threading
import time
from collections.abc import Callable


class NonceManager:
    def __init__(
        self,
        *,
        ttl_seconds: float = 180.0,
        max_entries: int = 100_000,
        clock: Callable[[], float] = time.monotonic,
    ) -> None:
        if ttl_seconds <= 0:
            raise ValueError("ttl_seconds must be positive")
        self._ttl = float(ttl_seconds)
        self._max_entries = max_entries
        self._clock = clock
        self._seen: dict[tuple[str, str], float] = {}
        self._lock = threading.Lock()

    def consume(self, scope: str, nonce: str, *, ttl: float | None = None) -> bool:
        """Record a nonce; ``False`` means it was already used."""
        if not nonce:
            return False
        lifetime = self._ttl if ttl is None else float(ttl)
        now = self._clock()
        with self._lock:
            if len(self._seen) >= self._max_entries:
                self._prune(now)
                if len(self._seen) >= self._max_entries:
                    # Never grow without bound: refuse rather than forget live
                    # nonces, which would reopen the replay window.
                    return False
            expires_at = self._seen.get((scope, nonce))
            if expires_at is not None and expires_at > now:
                return False
            self._seen[(scope, nonce)] = now + lifetime
            return True

    def is_known(self, scope: str, nonce: str) -> bool:
        with self._lock:
            expires_at = self._seen.get((scope, nonce))
            return expires_at is not None and expires_at > self._clock()

    def reset(self) -> None:
        with self._lock:
            self._seen.clear()

    def _prune(self, now: float) -> None:
        expired = [key for key, expires_at in self._seen.items() if expires_at <= now]
        for key in expired:
            del self._seen[key]

    def __len__(self) -> int:
        with self._lock:
            return len(self._seen)


#: Process-wide store shared by the ATM dependency.
ATM_NONCES = NonceManager(ttl_seconds=180.0)
