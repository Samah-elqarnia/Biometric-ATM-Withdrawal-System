"""R-095: GET /admin/status, read-only technical status for the admin role."""

import json
import os
import re

import pytest

from backend.app.tests.test_rbac_http import USERS
from backend.app.tests.test_security_flow import _login, secure  # noqa: F401
from security.authorization.roles import Role

SECRET_PATTERNS = (
    re.compile(r"password", re.I),
    re.compile(r"secret", re.I),
    re.compile(r"token", re.I),
    re.compile(r"[\w.+-]+@[\w-]+\.[\w.]+"),  # e-mail address
    re.compile(r"postgres(ql)?(\+\w+)?://", re.I),  # connection string
)


def test_admin_gets_the_status(secure):
    http = secure["http"]
    response = http.get("/admin/status", headers=_login(http, USERS[Role.ADMIN]))
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["version"]
    assert set(body["thresholds"]) == {"face", "fingerprint", "fusion", "fusion_weight"}
    assert all(isinstance(v, float) for v in body["thresholds"].values())
    assert set(body["rate_limits"]) >= {"login_max_attempts", "login_window_seconds"}
    assert body["features"] == {"ENABLE_IDENTIFICATION": False, "FACE_DETECTION": "off"}
    assert body["database"] == "ok"
    assert body["counts"] == {"active_clients": 0, "active_templates": 0}


def test_feature_flag_is_read_from_the_environment(secure, monkeypatch):
    monkeypatch.setenv("ENABLE_IDENTIFICATION", "true")
    http = secure["http"]
    body = http.get("/admin/status", headers=_login(http, USERS[Role.ADMIN])).json()
    assert body["features"]["ENABLE_IDENTIFICATION"] is True


@pytest.mark.parametrize(("value", "expected"), [
    ("required", "required"), (" Required ", "required"), ("off", "off"), ("maybe", "invalid"),
])
def test_face_detection_mode_is_exposed_read_only(secure, monkeypatch, value, expected):
    monkeypatch.setenv("FACE_DETECTION", value)
    http = secure["http"]
    body = http.get("/admin/status", headers=_login(http, USERS[Role.ADMIN])).json()
    assert body["features"]["FACE_DETECTION"] == expected


@pytest.mark.parametrize("role", [Role.AGENT, Role.SUPERVISOR, Role.AUDITOR])
def test_other_roles_are_refused(secure, role):
    http = secure["http"]
    response = http.get("/admin/status", headers=_login(http, USERS[role]))
    assert response.status_code == 403
    assert response.json()["detail"] == {
        "code": "authorization_failed",
        "message": "Permission 'view_config' required",
    }


def test_without_token_is_401(secure):
    response = secure["http"].get("/admin/status")
    assert response.status_code == 401
    assert response.json()["detail"]["code"] == "authentication_failed"


def test_response_leaks_no_secret_nor_identifier(secure):
    http = secure["http"]
    admin = _login(http, USERS[Role.ADMIN])
    text = http.get("/admin/status", headers=admin).text
    for name in ("JWT_SECRET", "AUDIT_HMAC_KEY", "SECURITY_HMAC_KEY", "TEMPLATE_ENCRYPTION_KEYS", "ATM_KEYS"):
        value = os.environ.get(name, "")
        assert not value or value not in text, name
    for pattern in SECRET_PATTERNS:
        assert not pattern.search(text), pattern.pattern
    assert "key" not in text.lower()
    assert secure["atm"].id not in text
    assert "admin-e2e" not in text
    assert set(json.loads(text)) == {
        "version", "thresholds", "rate_limits", "features", "database", "counts",
    }
