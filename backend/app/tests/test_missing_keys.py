"""E3-7: a missing security key gives a clean 503, never a 500 or a leaked variable name."""

import pytest
from sqlalchemy import select

from backend.app.models import AuditEvent
from backend.app.tests.test_security_flow import _atm_headers, _login, secure  # noqa: F401

ALL_KEYS = (
    "JWT_SECRET", "AUDIT_HMAC_KEY", "SECURITY_HMAC_KEY", "TEMPLATE_ENCRYPTION_KEYS",
    "TEMPLATE_ENCRYPTION_KEY", "TEMPLATE_KEY_VERSION", "ATM_KEYS",
)
EXPECTED = {"code": "security_misconfigured", "message": "Security service is not configured"}


def _assert_clean_503(response):
    assert response.status_code == 503, response.text
    assert response.json() == {"detail": EXPECTED}
    for name in ALL_KEYS:  # no variable name, no trace in the body
        assert name not in response.text
    assert "Traceback" not in response.text


def _drop(monkeypatch, *names):
    for name in names:
        monkeypatch.delenv(name, raising=False)


def test_login_without_jwt_secret_is_503_and_journals_no_success(secure, monkeypatch, caplog):
    http, db = secure["http"], secure["db"]
    _drop(monkeypatch, "JWT_SECRET")
    with caplog.at_level("ERROR", logger="backend.app.errors"):
        response = http.post("/auth/login", json={
            "username": "agent-e2e", "password": "e2e-staff-password-1234",
        })
    _assert_clean_503(response)
    # The token is issued before the event is written: no successful login journaled.
    assert db.scalar(select(AuditEvent).where(AuditEvent.event_type == "staff_login")) is None
    # The real reason stays in the server log.
    assert "JWT_SECRET" in caplog.text


def test_login_without_any_key_is_503(secure, monkeypatch):
    _drop(monkeypatch, *ALL_KEYS)
    _assert_clean_503(secure["http"].post("/auth/login", json={
        "username": "agent-e2e", "password": "e2e-staff-password-1234",
    }))


@pytest.mark.parametrize("missing", [ALL_KEYS, ("TEMPLATE_ENCRYPTION_KEYS", "TEMPLATE_ENCRYPTION_KEY")])
def test_enroll_without_keys_is_503(secure, monkeypatch, missing):
    http = secure["http"]
    agent = _login(http, "agent-e2e")
    _drop(monkeypatch, *missing)
    response = http.post("/enroll", headers=agent, data={
        "first_name": "No", "last_name": "Keys", "cnie": "NOKEY-1",
        "phone": "000000000", "email": "nokey@example.test", "consent": "true",
    }, files={
        "face_image": ("face.png", b"\x89PNG not really", "image/png"),
        "fingerprint_image": ("finger.png", b"\x89PNG not really", "image/png"),
    })
    _assert_clean_503(response)


def test_challenge_without_keys_is_503(secure, monkeypatch):
    http, atm = secure["http"], secure["atm"]
    headers = _atm_headers(atm.id, "POST", "/auth/challenge")
    _drop(monkeypatch, *ALL_KEYS)
    _assert_clean_503(http.post(
        "/auth/challenge", json={"identifier": "x", "amount": "10.00"}, headers=headers,
    ))


@pytest.mark.parametrize("path", ["/audit/events", "/audit/integrity"])
def test_audit_without_keys_is_503(secure, monkeypatch, path):
    http = secure["http"]
    auditor = _login(http, "auditor-e2e")
    _drop(monkeypatch, *ALL_KEYS)
    _assert_clean_503(http.get(path, headers=auditor))


def test_audit_integrity_without_audit_key_is_503(secure, monkeypatch):
    """A valid token but no AUDIT_HMAC_KEY: 503, not a 200 "chain invalid" report."""
    http = secure["http"]
    auditor = _login(http, "auditor-e2e")
    _drop(monkeypatch, "AUDIT_HMAC_KEY")
    _assert_clean_503(http.get("/audit/integrity", headers=auditor))


@pytest.mark.parametrize("password", ["e2e-staff-password-1234", "wrong-password-0000"])
def test_login_misconfiguration_is_503_whatever_the_password_and_uses_no_quota(
    secure, monkeypatch, password,
):
    """Keys are read before the limiter and the password check (G9 retouch)."""
    from backend.app.routers.auth import LOGIN_IP_LIMITER, LOGIN_LIMITER

    http = secure["http"]
    LOGIN_LIMITER.reset("user:agent-e2e")
    _drop(monkeypatch, "JWT_SECRET")
    for _ in range(8):  # more than LOGIN_MAX_ATTEMPTS: still 503, never 429
        _assert_clean_503(http.post("/auth/login", json={
            "username": "agent-e2e", "password": password,
        }))
    monkeypatch.undo()
    assert LOGIN_LIMITER._counters.get("user:agent-e2e", (0.0, 0))[1] == 0
    assert all(count == 0 for _, count in LOGIN_IP_LIMITER._counters.values())
    # No unit was consumed: a correct login right after is accepted.
    _login(http, "agent-e2e")
