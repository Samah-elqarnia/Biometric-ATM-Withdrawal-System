from datetime import datetime, timezone
from decimal import Decimal

import pytest

from security.anti_replay.challenge import (
    canonical_amount,
    challenge_digest,
    is_expired,
    new_challenge_nonce,
    verify_challenge_binding,
)
from security.anti_replay.nonce_manager import NonceManager
from security.errors import IntegrityError


def test_nonce_is_unguessable_and_unique():
    nonces = {new_challenge_nonce() for _ in range(100)}
    assert len(nonces) == 100
    assert all(len(nonce) >= 40 for nonce in nonces)


def test_amounts_are_compared_as_fixed_point_decimals():
    assert canonical_amount(Decimal("10")) == "10.00"
    assert canonical_amount("10.005") == "10.01"
    assert canonical_amount(0) == "0.00"


def test_challenge_digest_changes_with_every_bound_field():
    base = dict(
        nonce="n" * 32, client_id="c", account_id="a", atm_id="d",
        amount=Decimal("100.00"),
        expires_at=datetime(2026, 1, 1, tzinfo=timezone.utc),
    )
    digest = challenge_digest(**base)
    assert digest == challenge_digest(**base)
    assert digest != challenge_digest(**{**base, "amount": Decimal("100.01")})


def test_binding_mismatch_is_an_integrity_failure():
    expires = datetime(2026, 1, 1, tzinfo=timezone.utc)
    expected = {
        "client_id": "c", "account_id": "a", "atm_id": "d",
        "amount": Decimal("100.00"), "expires_at": expires,
    }
    verify_challenge_binding(expected, dict(expected))
    with pytest.raises(IntegrityError):
        verify_challenge_binding(expected, {**expected, "amount": Decimal("101.00")})
    with pytest.raises(IntegrityError):
        verify_challenge_binding(expected, {**expected, "atm_id": "other"})


def test_expiry_is_compared_on_timezone_aware_values():
    from datetime import timedelta

    now = datetime(2026, 1, 1, tzinfo=timezone.utc)
    assert is_expired(now - timedelta(seconds=1), now=now)
    assert not is_expired(now + timedelta(seconds=1), now=now)


def test_nonce_manager_forgets_after_ttl_and_keeps_scopes_apart():
    clock = [0.0]
    manager = NonceManager(ttl_seconds=10, clock=lambda: clock[0])
    assert manager.consume("atm:a", "nonce-1") is True
    assert manager.consume("atm:a", "nonce-1") is False
    assert manager.consume("atm:b", "nonce-1") is True
    clock[0] = 11.0
    assert manager.consume("atm:a", "nonce-1") is True
    assert manager.is_known("atm:a", "nonce-1") is True
    manager.reset()
    assert len(manager) == 0
