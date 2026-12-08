"""RFC 6238 TOTP, implemented on the standard library.

A second factor for high-value withdrawals. The secret is stored encrypted by
the caller, a code is accepted once only (the used time step is persisted), and
a TOTP code never replaces a refused biometric decision: it only confirms a
biometric acceptance that was already obtained.
"""

from __future__ import annotations

import base64
import binascii
import hashlib
import hmac
import secrets
import struct
import time
from urllib.parse import quote, urlencode

from security.config import totp_digits, totp_issuer, totp_period, totp_window
from security.errors import AuthenticationError, ReplayError

SECRET_BYTES = 20
_ALPHABET = "ABCDEFGHIJKLMNOPQRSTUVWXYZ234567"
CODE_LENGTH_MIN = 6
CODE_LENGTH_MAX = 8


def generate_secret(length_bytes: int = SECRET_BYTES) -> str:
    """Return a base32 secret without padding, as authenticator apps expect."""
    raw = secrets.token_bytes(length_bytes)
    return base64.b32encode(raw).decode("ascii").rstrip("=")


def normalize_secret(secret: str) -> bytes:
    cleaned = "".join(secret.split()).upper().replace("-", "")
    padding = "=" * (-len(cleaned) % 8)
    try:
        raw = base64.b32decode(cleaned + padding, casefold=True)
    except (ValueError, binascii.Error) as exc:
        raise AuthenticationError("TOTP secret is malformed") from exc
    if len(raw) < 10:
        raise AuthenticationError("TOTP secret is too short")
    return raw


def _code(secret: bytes, counter: int, digits: int) -> str:
    digest = hmac.new(secret, struct.pack(">Q", counter), hashlib.sha1).digest()
    offset = digest[-1] & 0x0F
    value = struct.unpack(">I", digest[offset:offset + 4])[0] & 0x7FFFFFFF
    return str(value % (10 ** digits)).zfill(digits)


def current_step(timestamp: float | None = None, *, period: int | None = None) -> int:
    return int((timestamp if timestamp is not None else time.time()) // (period or totp_period()))


def totp(
    secret: str,
    *,
    timestamp: float | None = None,
    period: int | None = None,
    digits: int | None = None,
) -> str:
    step = current_step(timestamp, period=period)
    return _code(normalize_secret(secret), step, digits or totp_digits())


def verify_code(
    secret: str,
    code: str,
    *,
    last_used_step: int | None = None,
    timestamp: float | None = None,
    period: int | None = None,
    digits: int | None = None,
    window: int | None = None,
) -> int:
    """Verify a code and return its time step.

    ``ReplayError`` when the step was already used (the same code cannot be
    presented twice), ``AuthenticationError`` when no step matches.
    """
    candidate = (code or "").strip().replace(" ", "")
    expected_digits = digits or totp_digits()
    if not candidate.isdigit() or not (
        CODE_LENGTH_MIN <= len(candidate) <= CODE_LENGTH_MAX
    ):
        raise AuthenticationError("TOTP code is malformed")
    if len(candidate) != expected_digits:
        raise AuthenticationError("TOTP code has the wrong length")

    key = normalize_secret(secret)
    step = current_step(timestamp, period=period)
    tolerance = totp_window() if window is None else window
    matches = [
        step + offset
        for offset in range(-tolerance, tolerance + 1)
        if hmac.compare_digest(_code(key, step + offset, expected_digits), candidate)
    ]
    if not matches:
        raise AuthenticationError("TOTP code is invalid or expired")
    matched = max(matches)
    if last_used_step is not None and matched <= last_used_step:
        raise ReplayError("TOTP code was already used")
    return matched


def provisioning_uri(
    secret: str, *, account_name: str, issuer: str | None = None
) -> str:
    """``otpauth://`` URI shown once at enrolment (the client builds the QR)."""
    label = quote(f"{issuer or totp_issuer()}:{account_name}", safe="")
    query = urlencode({
        "secret": secret,
        "issuer": issuer or totp_issuer(),
        "algorithm": "SHA1",
        "digits": totp_digits(),
        "period": totp_period(),
    })
    return f"otpauth://totp/{label}?{query}"
