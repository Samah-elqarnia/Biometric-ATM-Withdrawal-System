import hashlib
import hmac
import secrets

import pytest

from security.anti_replay.nonce_manager import NonceManager
from security.authentication.atm_auth import sign_request, verify_request
from security.errors import AuthenticationError, ReplayError

SECRET = "a" * 40
ATM = "atm-test"
NOW = 1_700_000_000
BODY = b'{"amount":"10.00"}'


def _sign(**overrides):
    values = {
        "secret": SECRET, "atm_id": ATM, "timestamp": NOW,
        "nonce": secrets.token_urlsafe(24), "method": "POST",
        "path": "/withdrawals/authorize", "body": BODY,
    }
    values.update(overrides)
    return sign_request(**values)


def _verify(**overrides):
    values = {
        "atm_id": ATM, "timestamp": str(NOW), "nonce": secrets.token_urlsafe(24),
        "signature": "", "method": "POST", "path": "/withdrawals/authorize",
        "body": BODY, "secret": SECRET, "now": NOW,
    }
    values.update(overrides)
    if not values["signature"]:
        values["signature"] = sign_request(
            values["secret"], values["atm_id"], values["timestamp"],
            values["nonce"], values["method"], values["path"], values["body"],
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


def test_body_modified_after_signing_is_refused():
    nonce = secrets.token_urlsafe(24)
    signature = _sign(nonce=nonce)
    with pytest.raises(AuthenticationError):
        _verify(nonce=nonce, signature=signature, body=b'{"amount":"9999.00"}')


def test_signature_over_a_different_body_hash_fails():
    nonce = secrets.token_urlsafe(24)
    signature = _sign(nonce=nonce, body=b"other")
    with pytest.raises(AuthenticationError):
        _verify(nonce=nonce, signature=signature)
    assert _verify(nonce=nonce, signature=signature, body=b"other") == ATM


def test_empty_body_is_signed_and_verified():
    nonce = secrets.token_urlsafe(24)
    signature = _sign(nonce=nonce, body=b"")
    assert _verify(nonce=nonce, signature=signature, body=b"") == ATM
    with pytest.raises(AuthenticationError):
        _verify(nonce=nonce, signature=signature, body=b" ")


def test_query_string_is_part_of_the_signature():
    nonce = secrets.token_urlsafe(24)
    signature = _sign(nonce=nonce, query="x=1")
    with pytest.raises(AuthenticationError):
        _verify(nonce=nonce, signature=signature, query="x=2")
    with pytest.raises(AuthenticationError):
        _verify(nonce=nonce, signature=signature)      # query removed after signing
    with pytest.raises(AuthenticationError):
        _verify(nonce=nonce, signature=signature, query="x=1&y=2")
    assert _verify(nonce=nonce, signature=signature, query="x=1") == ATM


def test_query_without_a_leading_question_mark_is_ignored_by_callers():
    """The caller passes the raw query without '?': the code adds it itself."""
    nonce = secrets.token_urlsafe(24)
    with_path = _sign(nonce=nonce, query="x=1")
    with pytest.raises(AuthenticationError):
        _verify(nonce=nonce, signature=with_path, query="?x=1")


def test_newline_in_the_query_is_refused():
    with pytest.raises(AuthenticationError):
        _sign(query="x=1\nHost: evil")


def test_query_signature_vector_matches_the_signer():
    """Cross-language vector: signer.test.js asserts the same value."""
    assert sign_request(
        "demo-atm-secret-0123456789abcdef0123456789abcdef",
        "55555555-5555-4555-8555-555555555555", "1700000000",
        "0123456789abcdef0123456789abcdef", "POST", "/auth/challenge", b"", "x=1",
    ) == "e5271329175acbfc965b8b1e9e6a44456ae1c170846c5ed513ed045df932215b"


def test_old_format_signature_without_body_hash_is_refused():
    nonce = secrets.token_urlsafe(24)
    old = "\n".join([ATM, str(NOW), nonce, "POST", "/withdrawals/authorize"])
    legacy = hmac.new(SECRET.encode(), old.encode(), hashlib.sha256).hexdigest()
    for body in (BODY, b""):
        with pytest.raises(AuthenticationError):
            _verify(nonce=nonce, signature=legacy, body=body)


def test_replay_with_the_same_body_is_still_refused():
    nonces = NonceManager(ttl_seconds=600)
    nonce = secrets.token_urlsafe(24)
    signature = _sign(nonce=nonce)
    assert _verify(nonce=nonce, signature=signature, nonces=nonces) == ATM
    with pytest.raises(ReplayError):
        _verify(nonce=nonce, signature=signature, nonces=nonces)


def test_a_refused_body_does_not_consume_the_nonce():
    nonces = NonceManager(ttl_seconds=600)
    nonce = secrets.token_urlsafe(24)
    signature = _sign(nonce=nonce)
    with pytest.raises(AuthenticationError):
        _verify(nonce=nonce, signature=signature, body=b"tampered", nonces=nonces)
    assert _verify(nonce=nonce, signature=signature, nonces=nonces) == ATM
