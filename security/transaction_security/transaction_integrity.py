"""Transaction integrity: one signature over every field that moves money.

The ATM signs the exact withdrawal it wants authorised. The backend rebuilds
the same digest from the request body it parsed, so changing the amount, the
account or the session in transit (or replaying an old signature on another
payload) no longer verifies.
"""

from __future__ import annotations

import hashlib
import hmac
from decimal import Decimal
from typing import Any, Mapping

from security.anti_replay.challenge import canonical_amount
from security.errors import IntegrityError, SecurityConfigurationError

MIN_SIGNATURE_LENGTH = 64


def _normalize(value: Any) -> str:
    if isinstance(value, bool):
        return "true" if value else "false"
    if isinstance(value, Decimal):
        return canonical_amount(value)
    if value is None:
        return ""
    return str(value)


def canonical_payload(kind: str, fields: Mapping[str, Any]) -> bytes:
    """Deterministic text: sorted keys, fixed amount format, no whitespace."""
    parts = [kind]
    for name in sorted(fields):
        parts.append(f"{name}={_normalize(fields[name])}")
    body = "\n".join(parts)
    if any("\n" in str(value) for value in fields.values()):
        raise IntegrityError("Transaction fields cannot contain newlines")
    return body.encode("utf-8")


def transaction_digest(
    *,
    kind: str,
    client_id: str,
    account_id: str,
    amount: Decimal | str | int,
    idempotency_key: str,
    session_id: str = "",
    challenge_id: str = "",
    atm_id: str = "",
) -> str:
    fields = {
        "account_id": account_id,
        "amount": amount,
        "atm_id": atm_id,
        "challenge_id": challenge_id,
        "client_id": client_id,
        "idempotency_key": idempotency_key,
        "session_id": session_id,
    }
    return hashlib.sha256(canonical_payload(kind, fields)).hexdigest()


def operation_digest(kind: str, fields: Mapping[str, Any]) -> str:
    """Generic digest for supervisor approval of a specific operation."""
    return hashlib.sha256(canonical_payload(kind, fields)).hexdigest()


def sign_digest(secret: str, digest: str) -> str:
    if not secret:
        raise SecurityConfigurationError("A transaction signing secret is required")
    return hmac.new(
        secret.encode("utf-8"), digest.encode("ascii"), hashlib.sha256
    ).hexdigest()


def verify_digest(secret: str, digest: str, signature: str) -> None:
    if not signature or len(signature.strip()) < MIN_SIGNATURE_LENGTH:
        raise IntegrityError("Transaction signature is missing or malformed")
    expected = sign_digest(secret, digest)
    if not hmac.compare_digest(expected, signature.strip().lower()):
        raise IntegrityError("Transaction signature does not match the payload")


def require_transaction_signature(
    secret: str, *, signature: str, fields: Mapping[str, Any]
) -> None:
    """Verify a signature over exactly the supplied fields (``kind`` included)."""
    payload = dict(fields)
    kind = str(payload.pop("kind", "withdrawal"))
    digest = hashlib.sha256(canonical_payload(kind, payload)).hexdigest()
    verify_digest(secret, digest, signature)
