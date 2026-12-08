import base64
import json

import jwt
import pytest

from security.authentication.jwt_handler import (
    APPROVAL,
    create_token,
    decode_token,
)
from security.errors import AuthenticationError

SECRET = b"j" * 32


def test_access_token_roundtrip():
    token = create_token("user-1", "agent", secret=SECRET)
    claims = decode_token(token, secret=SECRET)
    assert claims.subject == "user-1"
    assert claims.role == "agent"
    assert claims.token_type == "access"
    assert claims.jti
    assert claims.expires_at > claims.issued_at


def test_token_type_is_enforced():
    token = create_token("user-1", "supervisor", token_type=APPROVAL,
                         extra={"operation_digest": "a" * 64}, secret=SECRET)
    assert decode_token(token, expected_type=APPROVAL, secret=SECRET).subject == "user-1"
    with pytest.raises(AuthenticationError):
        decode_token(token, expected_type="access", secret=SECRET)


def test_expired_and_tampered_tokens_are_refused():
    expired = create_token("user-1", "agent", ttl_seconds=-5, secret=SECRET)
    with pytest.raises(AuthenticationError):
        decode_token(expired, secret=SECRET)

    token = create_token("user-1", "agent", secret=SECRET)
    header, payload, signature = token.split(".")
    forged = f"{header}.{payload}.{'0' * len(signature)}"
    with pytest.raises(AuthenticationError):
        decode_token(forged, secret=SECRET)


def test_unsigned_alg_none_token_is_refused():
    payload = {
        "sub": "attacker", "role": "admin", "typ": "access", "jti": "x",
        "iat": 1, "exp": 9999999999, "iss": "biometric-atm",
        "aud": "biometric-atm-api",
    }
    token = jwt.encode(payload, key="", algorithm="none")
    with pytest.raises(AuthenticationError):
        decode_token(token, secret=SECRET)


def test_reserved_claims_cannot_be_overridden():
    with pytest.raises(AuthenticationError):
        create_token("user-1", "agent", extra={"sub": "someone-else"}, secret=SECRET)


def test_missing_claims_are_refused():
    header = base64.urlsafe_b64encode(
        json.dumps({"alg": "HS256", "typ": "JWT"}).encode()
    ).rstrip(b"=")
    body = base64.urlsafe_b64encode(
        json.dumps({"sub": "user-1", "role": "agent"}).encode()
    ).rstrip(b"=")
    token = f"{header.decode()}.{body.decode()}.signature"
    with pytest.raises(AuthenticationError):
        decode_token(token, secret=SECRET)


def test_missing_token_is_refused():
    with pytest.raises(AuthenticationError):
        decode_token("", secret=SECRET)
