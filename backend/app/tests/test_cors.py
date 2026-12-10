"""E2-1: optional CORS, never for ATM headers; absent unless CORS_ORIGINS is set."""

import pytest
from fastapi import FastAPI, HTTPException
from fastapi.testclient import TestClient

from backend.app.config import cors_origins
from backend.app.cors import install_cors
from backend.app.errors import install_error_handlers
from backend.app.main import app as real_app

ALLOWED = "http://localhost:5173"


def _app(monkeypatch, origins):
    """Same wiring as backend.app.main, with CORS_ORIGINS set for this app only."""
    if origins is None:
        monkeypatch.delenv("CORS_ORIGINS", raising=False)
    else:
        monkeypatch.setenv("CORS_ORIGINS", origins)
    demo = FastAPI()
    install_error_handlers(demo)
    installed = install_cors(demo)

    @demo.get("/clients")
    def clients():
        return []

    @demo.get("/limited")
    def limited():
        raise HTTPException(429, "Slow down", headers={"Retry-After": "30"})

    return demo, installed


def _preflight(http, origin=ALLOWED, headers="authorization,content-type", method="GET"):
    return http.options("/clients", headers={
        "Origin": origin, "Access-Control-Request-Method": method,
        "Access-Control-Request-Headers": headers,
    })


def test_real_app_without_variable_has_no_cors(monkeypatch):
    monkeypatch.delenv("CORS_ORIGINS", raising=False)
    with TestClient(real_app) as http:
        response = _preflight(http)
        assert response.status_code == 405
        assert response.json()["detail"]["code"] == "method_not_allowed"
        assert not any(k.startswith("access-control-") for k in response.headers)
        response = http.get("/no-such-route", headers={"Origin": ALLOWED})
        assert "access-control-allow-origin" not in response.headers
    demo, installed = _app(monkeypatch, None)
    assert installed is False


def test_allowed_origin_gets_cors_headers(monkeypatch):
    demo, installed = _app(monkeypatch, f"{ALLOWED}, http://localhost:5174")
    assert installed
    with TestClient(demo) as http:
        response = _preflight(http, headers="authorization,content-type,x-supervisor-approval")
        assert response.status_code == 200
        assert response.headers["access-control-allow-origin"] == ALLOWED
        methods = response.headers["access-control-allow-methods"]
        assert {m.strip() for m in methods.split(",")} == {"GET", "POST", "PUT", "DELETE"}
        assert "access-control-allow-credentials" not in response.headers
        response = http.get("/clients", headers={"Origin": ALLOWED})
        assert response.headers["access-control-allow-origin"] == ALLOWED
        # Errors keep the single format and expose Retry-After to the browser.
        response = http.get("/limited", headers={"Origin": ALLOWED})
        assert response.json()["detail"]["code"] == "rate_limited"
        assert response.headers["access-control-allow-origin"] == ALLOWED
        assert response.headers["access-control-expose-headers"] == "Retry-After"


def test_other_origin_gets_nothing(monkeypatch):
    demo, _ = _app(monkeypatch, ALLOWED)
    with TestClient(demo) as http:
        response = _preflight(http, origin="http://evil.example")
        assert response.status_code == 400
        assert "access-control-allow-origin" not in response.headers
        response = http.get("/clients", headers={"Origin": "http://evil.example"})
        assert "access-control-allow-origin" not in response.headers


@pytest.mark.parametrize("header", ["x-atm-signature", "x-atm-id", "x-transaction-signature"])
def test_atm_headers_are_never_allowed(monkeypatch, header):
    demo, _ = _app(monkeypatch, ALLOWED)
    with TestClient(demo) as http:
        response = _preflight(http, headers=f"content-type,{header}", method="POST")
        assert response.status_code == 400
        assert header not in response.headers.get("access-control-allow-headers", "").lower()


def test_wildcard_is_refused(monkeypatch):
    monkeypatch.setenv("CORS_ORIGINS", "*")
    with pytest.raises(ValueError):
        cors_origins()
