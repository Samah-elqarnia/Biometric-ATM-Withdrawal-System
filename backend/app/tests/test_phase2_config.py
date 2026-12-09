"""P2-011 (docs switch) and P2-009 (configurable challenge lifetime)."""

from datetime import datetime, timezone

import pytest
from fastapi.testclient import TestClient

from backend.app.config import CHALLENGE_TTL_SECONDS, challenge_ttl_seconds
from backend.app.main import app as default_app, create_app
from backend.app.tests.test_verification import challenge

DOC_ROUTES = ("/docs", "/redoc", "/openapi.json")


def test_docs_enabled_by_default(monkeypatch):
    monkeypatch.delenv("ENABLE_API_DOCS", raising=False)
    with TestClient(create_app()) as http:
        for route in DOC_ROUTES:
            assert http.get(route).status_code == 200, route
    with TestClient(default_app) as http:
        assert http.get("/openapi.json").status_code == 200


def test_docs_disabled_by_variable(monkeypatch):
    monkeypatch.setenv("ENABLE_API_DOCS", "0")
    with TestClient(create_app()) as http:
        for route in DOC_ROUTES:
            assert http.get(route).status_code == 404, route
        # « et rien d'autre » : une route protegee reste servie (401), jamais 404.
        assert http.get("/auth/me").status_code == 401


def test_docs_variable_other_than_zero_keeps_docs(monkeypatch):
    monkeypatch.setenv("ENABLE_API_DOCS", "1")
    with TestClient(create_app()) as http:
        assert http.get("/openapi.json").status_code == 200


def test_challenge_ttl_default_is_120(monkeypatch):
    monkeypatch.delenv("CHALLENGE_TTL_SECONDS", raising=False)
    assert CHALLENGE_TTL_SECONDS == 120
    assert challenge_ttl_seconds() == 120


def test_challenge_ttl_from_variable(monkeypatch):
    monkeypatch.setenv("CHALLENGE_TTL_SECONDS", "300")
    assert challenge_ttl_seconds() == 300


def _lifetime(issued):
    expires = datetime.fromisoformat(issued["expires_at"].replace("Z", "+00:00"))
    if expires.tzinfo is None:
        expires = expires.replace(tzinfo=timezone.utc)
    return (expires - datetime.now(timezone.utc)).total_seconds()


def test_challenge_uses_configured_ttl(context, enrolled, monkeypatch):
    monkeypatch.delenv("CHALLENGE_TTL_SECONDS", raising=False)
    assert 110 < _lifetime(challenge(context, enrolled)) <= 120
    monkeypatch.setenv("CHALLENGE_TTL_SECONDS", "600")
    assert 590 < _lifetime(challenge(context, enrolled)) <= 600


@pytest.mark.parametrize("value", ["0", "-5", "abc", "1.5", "999999999999", "86401"])
def test_invalid_challenge_ttl_fails_explicitly(context, enrolled, monkeypatch, value):
    monkeypatch.setenv("CHALLENGE_TTL_SECONDS", value)
    with pytest.raises(ValueError):
        challenge_ttl_seconds()
    response = context["http"].post(
        "/auth/challenge", json={"identifier": enrolled["id"], "amount": "100.00"},
    )
    assert response.status_code == 500
    assert response.json()["detail"] == {
        "code": "server_misconfigured", "message": "Server misconfiguration",
    }
    assert "CHALLENGE_TTL_SECONDS" not in response.text
