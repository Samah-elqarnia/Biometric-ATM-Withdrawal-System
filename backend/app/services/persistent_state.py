"""Database-backed anti-replay nonces and rate limiters.

Same public interface as ``security.anti_replay.NonceManager`` and
``security.rate_limiting.RateLimiter`` (which remain the in-memory defaults), but
the state lives in the database: it survives a restart and is shared by every
replica. Nonces and limiter keys (usernames, IPs, session ids) are stored only as
keyed hashes. Timestamps are Unix wall-clock seconds.
"""

from __future__ import annotations

import hashlib
import hmac
import logging
import math
import threading
import time
from collections.abc import Callable

from sqlalchemy import delete, func, select, update
from sqlalchemy.exc import IntegrityError, SQLAlchemyError
from sqlalchemy.orm import Session

from backend.app.models import RateLimitCounter, UsedNonce
from security.config import security_hmac_key
from security.errors import RateLimitError, SecurityError

logger = logging.getLogger(__name__)

SessionFactory = Callable[[], Session]
_PURGE_EVERY_WRITES = 200
_PURGE_MIN_INTERVAL = 60.0


def _digest(domain: str, value: str) -> str:
    """Keyed hash (HMAC-SHA256) of ``value``; plain SHA-256 if no key is set."""
    data = f"{domain}\x00{value}".encode("utf-8")
    try:
        return hmac.new(security_hmac_key(), data, hashlib.sha256).hexdigest()
    except SecurityError:
        return hashlib.sha256(data).hexdigest()


class _Purger:
    """Throttled purge of expired rows, driven by the write path."""

    def __init__(self, model, clock: Callable[[], float]) -> None:
        self._model = model
        self._clock = clock
        self._writes = 0
        self._last = 0.0
        self._lock = threading.Lock()

    def due(self) -> bool:
        with self._lock:
            self._writes += 1
            now = self._clock()
            if self._writes < _PURGE_EVERY_WRITES and now - self._last < _PURGE_MIN_INTERVAL:
                return False
            self._writes = 0
            self._last = now
            return True


def purge_expired(session: Session, now: float | None = None) -> int:
    """Delete every expired nonce and counter; returns the number of rows removed."""
    moment = time.time() if now is None else now
    removed = 0
    for model in (UsedNonce, RateLimitCounter):
        removed += session.execute(
            delete(model).where(model.expires_at <= moment)
        ).rowcount or 0
    session.commit()
    return removed


class DbNonceStore:
    """Single-use nonces in the ``used_nonces`` table (fails closed)."""

    def __init__(
        self, session_factory: SessionFactory, *, ttl_seconds: float = 180.0,
        clock: Callable[[], float] = time.time,
    ) -> None:
        if ttl_seconds <= 0:
            raise ValueError("ttl_seconds must be positive")
        self._factory = session_factory
        self._ttl = float(ttl_seconds)
        self._clock = clock
        self._purger = _Purger(UsedNonce, clock)

    def consume(self, scope: str, nonce: str, *, ttl: float | None = None) -> bool:
        """Record a nonce; ``False`` means already used (or the database failed)."""
        if not nonce:
            return False
        lifetime = self._ttl if ttl is None else float(ttl)
        now = self._clock()
        digest = _digest("nonce", nonce)
        try:
            with self._factory() as session:
                if self._purger.due():
                    purge_expired(session, now)
                session.execute(delete(UsedNonce).where(
                    UsedNonce.scope == scope, UsedNonce.nonce_hash == digest,
                    UsedNonce.expires_at <= now,
                ))
                session.add(UsedNonce(scope=scope, nonce_hash=digest, expires_at=now + lifetime))
                try:
                    session.commit()
                except IntegrityError:
                    session.rollback()
                    return False
                return True
        except SQLAlchemyError:
            # Fail closed: when replay state is unavailable the request is refused.
            logger.exception("nonce store unavailable; refusing the request")
            return False

    def is_known(self, scope: str, nonce: str) -> bool:
        with self._factory() as session:
            return session.scalar(select(UsedNonce.scope).where(
                UsedNonce.scope == scope, UsedNonce.nonce_hash == _digest("nonce", nonce),
                UsedNonce.expires_at > self._clock(),
            )) is not None

    def reset(self) -> None:
        with self._factory() as session:
            session.execute(delete(UsedNonce))
            session.commit()

    def purge(self) -> int:
        with self._factory() as session:
            removed = session.execute(
                delete(UsedNonce).where(UsedNonce.expires_at <= self._clock())
            ).rowcount or 0
            session.commit()
            return removed

    def __len__(self) -> int:
        with self._factory() as session:
            return session.scalar(select(func.count()).select_from(UsedNonce)) or 0


class DbRateLimiter:
    """Fixed-window limiter with the semantics of ``RateLimiter``, stored in the DB.

    ``name`` namespaces the keys so several limiters share the table.
    """

    def __init__(
        self, session_factory: SessionFactory, *, name: str, limit: int,
        window_seconds: float, clock: Callable[[], float] = time.time,
    ) -> None:
        if limit <= 0 or window_seconds <= 0:
            raise ValueError("limit and window_seconds must be positive")
        self._factory = session_factory
        self._name = name
        self._limit = limit
        self._window = float(window_seconds)
        self._clock = clock
        self._purger = _Purger(RateLimitCounter, clock)

    def _h(self, key: str) -> str:
        return _digest(f"rl:{self._name}", key)

    def _live(self, session: Session, key: str, now: float):
        return session.execute(select(
            RateLimitCounter.count, RateLimitCounter.window_start,
        ).where(
            RateLimitCounter.key_hash == self._h(key), RateLimitCounter.expires_at > now,
        )).first()

    def attempts(self, key: str) -> int:
        with self._factory() as session:
            row = self._live(session, key, self._clock())
            return row.count if row else 0

    def retry_after(self, key: str) -> int:
        now = self._clock()
        with self._factory() as session:
            row = self._live(session, key, now)
        remaining = (row.window_start + self._window - now) if row else 0
        return max(1, math.ceil(remaining)) if remaining > 0 else 0

    def _error(self, key: str) -> RateLimitError:
        retry_after = self.retry_after(key) or math.ceil(self._window)
        error = RateLimitError(f"Too many attempts; retry in {retry_after} seconds")
        error.retry_after = retry_after
        return error

    def check(self, key: str) -> None:
        if self.attempts(key) >= self._limit:
            raise self._error(key)

    def hit(self, key: str) -> float:
        now = self._clock()
        digest = self._h(key)
        with self._factory() as session:
            if self._purger.due():
                purge_expired(session, now)
            for _ in range(3):
                bumped = session.execute(
                    update(RateLimitCounter).where(
                        RateLimitCounter.key_hash == digest,
                        RateLimitCounter.expires_at > now,
                    ).values(count=RateLimitCounter.count + 1)
                ).rowcount
                if bumped:
                    break
                session.execute(delete(RateLimitCounter).where(
                    RateLimitCounter.key_hash == digest, RateLimitCounter.expires_at <= now,
                ))
                session.add(RateLimitCounter(
                    key_hash=digest, count=1, window_start=now, expires_at=now + self._window,
                ))
                try:
                    session.flush()
                    break
                except IntegrityError:  # another worker opened the window first
                    session.rollback()
            row = session.execute(select(
                RateLimitCounter.count, RateLimitCounter.window_start,
            ).where(RateLimitCounter.key_hash == digest)).one()
            session.commit()
        if row.count > self._limit:
            raise self._error(key)
        return row.window_start

    def refund(self, key: str, window_start: float | None = None) -> None:
        now = self._clock()
        conditions = [
            RateLimitCounter.key_hash == self._h(key),
            RateLimitCounter.expires_at > now, RateLimitCounter.count > 0,
        ]
        if window_start is not None:
            conditions.append(RateLimitCounter.window_start == window_start)
        with self._factory() as session:
            session.execute(update(RateLimitCounter).where(*conditions).values(
                count=RateLimitCounter.count - 1))
            session.commit()

    def reset(self, key: str | None = None) -> None:
        with self._factory() as session:
            if key is None:
                # Keys are hashed, so a limiter cannot select its own rows: clear all.
                session.execute(delete(RateLimitCounter))
            else:
                session.execute(delete(RateLimitCounter).where(
                    RateLimitCounter.key_hash == self._h(key)))
            session.commit()


def install_persistent_stores(session_factory: SessionFactory) -> None:
    """Replace the in-memory nonce store and limiters of the backend by DB ones."""
    from backend.app import security_boundary
    from backend.app.routers import auth, identification
    from security.config import (
        atm_nonce_ttl_seconds, login_max_attempts, login_window_seconds,
    )

    security_boundary.NONCES = DbNonceStore(
        session_factory, ttl_seconds=float(atm_nonce_ttl_seconds()),
    )
    window = float(login_window_seconds())
    auth.LOGIN_LIMITER = DbRateLimiter(
        session_factory, name="login", limit=login_max_attempts(), window_seconds=window)
    auth.LOGIN_IP_LIMITER = DbRateLimiter(
        session_factory, name="login_ip", limit=login_max_attempts() * 4, window_seconds=window)
    auth.TOTP_LIMITER = DbRateLimiter(
        session_factory, name="totp", limit=5, window_seconds=60)
    identification.IDENTIFY_LIMITER = DbRateLimiter(
        session_factory, name="identify",
        limit=identification.IDENTIFY_MAX_PER_WINDOW,
        window_seconds=identification.IDENTIFY_WINDOW_SECONDS)
