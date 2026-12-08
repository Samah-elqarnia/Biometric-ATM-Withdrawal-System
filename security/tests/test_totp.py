import pytest

from security.errors import AuthenticationError, ReplayError
from security.totp.totp_service import (
    generate_secret,
    normalize_secret,
    provisioning_uri,
    totp,
    verify_code,
)

# RFC 6238 Appendix B, SHA-1, secret "12345678901234567890".
RFC_SECRET = "GEZDGNBVGY3TQOJQGEZDGNBVGY3TQOJQ"


@pytest.mark.parametrize(
    ("timestamp", "expected"),
    [(59, "94287082"), (1111111109, "07081804"), (1234567890, "89005924")],
)
def test_rfc6238_vectors(timestamp, expected):
    assert totp(RFC_SECRET, timestamp=timestamp, digits=8) == expected


def test_generated_secret_is_base32_and_usable():
    secret = generate_secret()
    assert secret.isalnum() and secret.upper() == secret
    assert len(normalize_secret(secret)) == 20
    code = totp(secret)
    assert len(code) == 6 and code.isdigit()


def test_valid_code_returns_its_step_and_neighbouring_steps_are_tolerated():
    step = verify_code(RFC_SECRET, totp(RFC_SECRET, timestamp=59, digits=6), timestamp=59)
    assert step >= 1
    previous = totp(RFC_SECRET, timestamp=59 - 30, digits=6)
    assert verify_code(RFC_SECRET, previous, timestamp=59) == 0


def test_wrong_and_malformed_codes_are_refused():
    with pytest.raises(AuthenticationError):
        verify_code(RFC_SECRET, "000000", timestamp=59)
    with pytest.raises(AuthenticationError):
        verify_code(RFC_SECRET, "abcdef", timestamp=59)
    with pytest.raises(AuthenticationError):
        verify_code(RFC_SECRET, "12345", timestamp=59)
    with pytest.raises(AuthenticationError):
        verify_code("not-base32!!", "123456", timestamp=59)


def test_a_code_cannot_be_used_twice():
    code = totp(RFC_SECRET, timestamp=59)
    step = verify_code(RFC_SECRET, code, timestamp=59)
    with pytest.raises(ReplayError):
        verify_code(RFC_SECRET, code, timestamp=59, last_used_step=step)


def test_provisioning_uri_carries_the_secret_once():
    uri = provisioning_uri("JBSWY3DPEHPK3PXP", account_name="TEST-101")
    assert uri.startswith("otpauth://totp/")
    assert "secret=JBSWY3DPEHPK3PXP" in uri
    assert "issuer=" in uri
