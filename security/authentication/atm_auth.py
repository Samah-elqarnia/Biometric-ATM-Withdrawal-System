"""ATM device authentication by HMAC-signed headers.

Each ATM holds a shared secret that never reaches the browser. A request is
accepted only when the signature over ``atm id | timestamp | nonce | method |
target | sha256(body)`` matches, the timestamp is inside the allowed clock skew and the nonce
has not been seen before. The method makes a signature captured on one endpoint
useless on another, the target is the path plus ``?query`` when the request has a
query string, and the SHA-256 of the raw request body binds the signature to the
exact bytes sent (E3-5): a body or a query altered after signing is refused.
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

#: E3-13: one message for an unknown ATM id AND a wrong signature, so a caller
#: cannot tell whether an ATM id exists.
INVALID_ATM_AUTHENTICATION = "Invalid ATM authentication"
#: Used only to spend the same HMAC work when the ATM id is unknown.
_DUMMY_SECRET = "unknown-atm-dummy-secret-0123456789abcdef"


def body_sha256(body: bytes) -> str:
    """Lowercase hex SHA-256 of the raw body (an empty body hashes the empty bytes)."""
    return hashlib.sha256(body).hexdigest()


def canonical_request(
    atm_id: str, timestamp: int | str, nonce: str, method: str, path: str,
    body: bytes, query: str = "",
) -> bytes:
    """Sign the whole request target: ``path`` alone, or ``path?query``.

    The query string is a separate argument so a caller can never sign a path
    that already contains one. The ``?`` is added only when a query exists, so
    a request without a query keeps the historical signature (no extra field).
    """
    target = f"{path}?{query}" if query else path
    parts = [atm_id, str(timestamp), nonce, method.upper(), target, body_sha256(body)]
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
    body: bytes,
    query: str = "",
) -> str:
    return hmac.new(
        secret.encode("utf-8"),
        canonical_request(atm_id, timestamp, nonce, method, path, body, query),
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
    body: bytes,
    secret: str | None,
    query: str = "",
    skew_seconds: int | None = None,
    now: float | None = None,
    nonces: "NonceManager | None" = None,
) -> str:
    """Return the authenticated ATM id or raise. Fail closed on any doubt.

    E3-13: every check that does not depend on the device (headers present,
    nonce and timestamp format, clock skew) runs BEFORE the device lookup, and
    an unknown id or a wrong signature give the same error after the same HMAC
    work. The nonce is consumed only after a valid signature.
    """
    if not (atm_id and timestamp and nonce and signature):
        raise AuthenticationError("Missing ATM authentication headers")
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

    known = secret is not None
    expected = sign_request(
        secret if known else _DUMMY_SECRET, atm_id, sent_at, nonce, method, path, body,
        query,
    )
    signature_ok = hmac.compare_digest(expected, signature.strip().lower())
    if not (known and signature_ok):
        raise AuthenticationError(INVALID_ATM_AUTHENTICATION)

    if nonces is not None:
        ttl = atm_nonce_ttl_seconds() + skew
        if not nonces.consume(f"atm:{atm_id}", nonce, ttl=ttl):
            raise ReplayError("ATM request nonce was already used")
    return atm_id
