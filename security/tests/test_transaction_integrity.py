from decimal import Decimal

import pytest

from security.errors import IntegrityError
from security.transaction_security.transaction_integrity import (
    operation_digest,
    require_transaction_signature,
    sign_digest,
    transaction_digest,
    verify_digest,
)

SECRET = "s" * 40
FIELDS = {
    "client_id": "client-1", "account_id": "account-1",
    "amount": Decimal("100.00"), "idempotency_key": "key-0001",
    "session_id": "session-1", "challenge_id": "challenge-1", "atm_id": "atm-1",
}


def test_digest_covers_every_amount_moving_field():
    base = transaction_digest(kind="withdrawal", **FIELDS)
    assert base == transaction_digest(kind="withdrawal", **FIELDS)
    assert base != transaction_digest(kind="withdrawal", **{**FIELDS, "amount": Decimal("100.01")})
    assert base != transaction_digest(kind="withdrawal", **{**FIELDS, "account_id": "other"})
    assert base != transaction_digest(kind="withdrawal", **{**FIELDS, "session_id": "other"})
    assert base != transaction_digest(kind="alternative", **FIELDS)


def test_decimal_and_string_amounts_hash_identically():
    assert transaction_digest(kind="withdrawal", **FIELDS) == transaction_digest(
        kind="withdrawal", **{**FIELDS, "amount": "100.00"}
    )


def test_signature_roundtrip_and_tampering():
    digest = transaction_digest(kind="withdrawal", **FIELDS)
    signature = sign_digest(SECRET, digest)
    verify_digest(SECRET, digest, signature)
    with pytest.raises(IntegrityError):
        verify_digest(SECRET, transaction_digest(
            kind="withdrawal", **{**FIELDS, "amount": Decimal("900.00")}), signature)
    with pytest.raises(IntegrityError):
        verify_digest(SECRET, digest, "0" * 64)
    with pytest.raises(IntegrityError):
        verify_digest(SECRET, digest, "")


def test_require_transaction_signature_checks_the_signed_payload():
    fields = {"kind": "withdrawal", **FIELDS}
    signature = sign_digest(SECRET, transaction_digest(kind="withdrawal", **FIELDS))
    require_transaction_signature(SECRET, signature=signature, fields=fields)
    with pytest.raises(IntegrityError):
        require_transaction_signature(
            SECRET, signature=signature, fields={**fields, "amount": Decimal("101.00")}
        )


def test_operation_digest_is_stable_and_boolean_aware():
    first = operation_digest("alternative", {"cnie_checked": True, "amount": "10.00"})
    second = operation_digest("alternative", {"amount": "10.00", "cnie_checked": True})
    assert first == second
    assert first != operation_digest("alternative", {"amount": "10.00", "cnie_checked": False})
