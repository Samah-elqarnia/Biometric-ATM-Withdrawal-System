import secrets

import pytest

from security.anti_replay.nonce_manager import NonceManager
from security.authentication.atm_auth import sign_request, verify_request
from security.errors import AuthenticationError, ReplayError

SECRET = "a" * 40
ATM = "atm-test"
NOW = 1_700_000_000


def _sign(**overrides):
    values = {
        "secret": SECRET, "atm_id": ATM, "timestamp": NOW,
        "nonce": secrets.token_urlsafe(24), "method": "POST",
        "path": "/withdrawals/authorize",
    }
    values.update(overrides)
    return sign_request(**values)


def _verify(**overrides):
    values = {
        "atm_id": ATM, "timestamp": str(NOW), "nonce": secrets.token_urlsafe(24),
        "signature": "", "method": "POST", "path": "/withdrawals/authorize",
        "secret": SECRET, "now": NOW,
    }
    values.update(overrides)
    if not values["signature"]:
        values["signature"] = sign_request(
            values["secret"], values["atm_id"], values["timestamp"],
            values["nonce"], values["method"], values["path"],
        )
    return verify_request(**values)


def test_valid_signature_returns_the_atm_id():
    assert _verify() == ATM


def test_signature_is_bound_to_method_and_path():
    nonce = secrets.token_urlsafe(24)
    signature = _sign(nonce=nonce)
    with pytest.raises(AuthenticationError):
        _verify(nonce=nonce, signature=signature, path="/auth/challenge")
    with pytest.raises(AuthenticationError):
        _verify(nonce=nonce, signature=signature, method="GET")


def test_wrong_secret_unknown_device_and_bad_signature_are_refused():
    nonce = secrets.token_urlsafe(24)
    signature = _sign(nonce=nonce)
    with pytest.raises(AuthenticationError):
        _verify(nonce=nonce, signature=signature, secret="b" * 40)
    with pytest.raises(AuthenticationError):
        _verify(nonce=nonce, signature=signature, secret=None)
    with pytest.raises(AuthenticationError):
        _verify(nonce=nonce, signature="0" * 64)


def test_unknown_device_and_bad_signature_give_the_same_error():
    """E3-13: the error does not reveal whether an ATM id exists."""
    nonce = secrets.token_urlsafe(24)
    signature = _sign(nonce=nonce)
    with pytest.raises(AuthenticationError) as unknown:
        _verify(nonce=nonce, signature=signature, secret=None)
    with pytest.raises(AuthenticationError) as forged:
        _verify(nonce=nonce, signature="0" * 64)
    assert unknown.value.as_detail() == forged.value.as_detail() == {
        "code": "authentication_failed", "message": "Invalid ATM authentication",
    }


def test_format_checks_run_before_the_device_lookup():
    """A malformed nonce or timestamp gives the same error for known and unknown ids."""
    for overrides in ({"nonce": "short"}, {"timestamp": "not-a-number"},
                      {"timestamp": str(NOW - 3600)}):
        with pytest.raises(AuthenticationError) as known:
            _verify(signature="0" * 64, **overrides)
        with pytest.raises(AuthenticationError) as unknown:
            _verify(signature="0" * 64, secret=None, **overrides)
        assert known.value.as_detail() == unknown.value.as_detail()
        assert known.value.message != "Invalid ATM authentication"


def test_unknown_device_does_not_consume_the_nonce():
    nonces = NonceManager(ttl_seconds=600)
    nonce = secrets.token_urlsafe(24)
    with pytest.raises(AuthenticationError):
        _verify(nonce=nonce, signature="0" * 64, secret=None, nonces=nonces)
    assert _verify(nonce=nonce, nonces=nonces) == ATM


def test_stale_and_future_timestamps_are_refused():
    with pytest.raises(AuthenticationError):
        _verify(timestamp=str(NOW - 3600))
    with pytest.raises(AuthenticationError):
        _verify(timestamp=str(NOW + 3600))


def test_missing_and_malformed_headers_are_refused():
    with pytest.raises(AuthenticationError):
        _verify(atm_id="")
    with pytest.raises(AuthenticationError):
        _verify(timestamp="not-a-number")
    with pytest.raises(AuthenticationError):
        _verify(nonce="short")


def test_replayed_nonce_is_refused():
    nonces = NonceManager(ttl_seconds=600)
    nonce = secrets.token_urlsafe(24)
    signature = _sign(nonce=nonce)
    assert _verify(nonce=nonce, signature=signature, nonces=nonces) == ATM
    with pytest.raises(ReplayError):
        _verify(nonce=nonce, signature=signature, nonces=nonces)


def test_newline_injection_is_refused():
    with pytest.raises(AuthenticationError):
        _sign(nonce="abc\ndefghijklmnop")
