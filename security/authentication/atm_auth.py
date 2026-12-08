"""ATM device authentication by HMAC-signed headers.

Each ATM holds a shared secret that never reaches the browser. A request is
accepted only when the signature over ``atm id | timestamp | nonce | method |
path`` matches, the timestamp is inside the allowed clock skew and the nonce
has not been seen before. The method and path make a signature captured on one
endpoint useless on another.
"""

from __future__ import annotations

import hashlib
import hmac
import time
from typing import TYPE_CHECKING

from security.config import atm_clock_skew_seconds, atm_nonce_ttl_seconds
from security.errors import AuthenticationError, ReplayError

if TYPE_CHECKING:  # pragma: no cover
    from security.anti_replay.nonce_manager import NonceManager

ATM_ID_HEADER = "X-ATM-ID"
ATM_TIMESTAMP_HEADER = "X-ATM-Timestamp"
ATM_NONCE_HEADER = "X-ATM-Nonce"
ATM_SIGNATURE_HEADER = "X-ATM-Signature"

MIN_NONCE_LENGTH = 16
MAX_NONCE_LENGTH = 128


def canonical_request(
    atm_id: str, timestamp: int | str, nonce: str, method: str, path: str
) -> bytes:
    parts = [atm_id, str(timestamp), nonce, method.upper(), path]
    if any("\n" in part for part in parts):
        raise AuthenticationError("ATM signature fields cannot contain newlines")
    return "\n".join(parts).encode("utf-8")


def sign_request(
    secret: str,
    atm_id: str,
    timestamp: int | str,
    nonce: str,
    method: str,
    path: str,
) -> str:
    return hmac.new(
        secret.encode("utf-8"),
        canonical_request(atm_id, timestamp, nonce, method, path),
        hashlib.sha256,
    ).hexdigest()


def verify_request(
    *,
    atm_id: str,
    timestamp: str,
    nonce: str,
    signature: str,
    method: str,
    path: str,
    secret: str | None,
    skew_seconds: int | None = None,
    now: float | None = None,
    nonces: "NonceManager | None" = None,
) -> str:
    """Return the authenticated ATM id or raise. Fail closed on any doubt."""
    if not (atm_id and timestamp and nonce and signature):
        raise AuthenticationError("Missing ATM authentication headers")
    if secret is None:
        raise AuthenticationError("Unknown ATM device")
    if not (MIN_NONCE_LENGTH <= len(nonce) <= MAX_NONCE_LENGTH):
        raise AuthenticationError("Malformed ATM nonce")
    try:
        sent_at = int(timestamp)
    except (TypeError, ValueError) as exc:
        raise AuthenticationError("Malformed ATM timestamp") from exc
    current = int(now if now is not None else time.time())
    skew = skew_seconds if skew_seconds is not None else atm_clock_skew_seconds()
    if abs(current - sent_at) > skew:
        raise AuthenticationError("ATM request timestamp is outside the allowed skew")

    expected = sign_request(secret, atm_id, sent_at, nonce, method, path)
    if not hmac.compare_digest(expected, signature.strip().lower()):
        raise AuthenticationError("Invalid ATM signature")

    if nonces is not None:
        ttl = atm_nonce_ttl_seconds() + skew
        if not nonces.consume(f"atm:{atm_id}", nonce, ttl=ttl):
            raise ReplayError("ATM request nonce was already used")
    return atm_id
