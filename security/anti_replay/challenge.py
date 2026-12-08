"""Challenge binding helpers.

A challenge is a one-time, short-lived authorisation request. Its nonce must be
unique, and every field that decides the debit (client, account, ATM, amount,
expiry) belongs to the digest, so a modified field is detectable even before
the service compares rows.
"""

from __future__ import annotations

import hashlib
import hmac
import secrets
from datetime import datetime, timezone
from decimal import ROUND_HALF_UP, Decimal
from typing import Mapping

from security.errors import IntegrityError

NONCE_BYTES = 32
AMOUNT_PLACES = Decimal("0.01")


def new_challenge_nonce() -> str:
    return secrets.token_urlsafe(NONCE_BYTES)


def canonical_amount(value: Decimal | str | int) -> str:
    amount = Decimal(value).quantize(AMOUNT_PLACES, rounding=ROUND_HALF_UP)
    if amount == Decimal("-0.00"):
        amount = Decimal("0.00")
    return f"{amount:.2f}"


def canonical_time(value: datetime) -> str:
    if value.tzinfo is None:
        value = value.replace(tzinfo=timezone.utc)
    return value.astimezone(timezone.utc).isoformat()


def challenge_binding(
    *,
    nonce: str,
    client_id: str,
    account_id: str,
    atm_id: str,
    amount: Decimal | str | int,
    expires_at: datetime,
) -> str:
    return "\x1f".join([
        "challenge-v1",
        nonce,
        client_id,
        account_id,
        atm_id,
        canonical_amount(amount),
        canonical_time(expires_at),
    ])


def challenge_digest(**fields: object) -> str:
    return hashlib.sha256(challenge_binding(**fields).encode("utf-8")).hexdigest()


def verify_challenge_binding(expected: Mapping[str, object], actual: Mapping[str, object]) -> None:
    """Compare two bound challenge descriptions field by field."""
    if set(expected) != set(actual):
        raise IntegrityError("Challenge fields do not match")
    for field, value in expected.items():
        other = actual[field]
        if isinstance(value, datetime) or isinstance(other, datetime):
            same = canonical_time(value) == canonical_time(other)  # type: ignore[arg-type]
        elif isinstance(value, Decimal) or isinstance(other, Decimal):
            same = canonical_amount(value) == canonical_amount(other)  # type: ignore[arg-type]
        else:
            same = hmac.compare_digest(str(value), str(other))
        if not same:
            raise IntegrityError(f"Challenge field {field!r} was modified")


def is_expired(expires_at: datetime, *, now: datetime | None = None) -> bool:
    moment = now or datetime.now(timezone.utc)
    if expires_at.tzinfo is None:
        expires_at = expires_at.replace(tzinfo=timezone.utc)
    if moment.tzinfo is None:
        moment = moment.replace(tzinfo=timezone.utc)
    return expires_at <= moment
