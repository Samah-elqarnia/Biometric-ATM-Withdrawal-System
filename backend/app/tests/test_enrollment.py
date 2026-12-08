from decimal import Decimal

import pytest
from sqlalchemy import select

from backend.app.config import demo_initial_balance
from backend.app.main import app
from backend.app.models import Account
from backend.app.security_boundary import get_actor
from biometrics.evaluation.experiments import generate_capture


def _files():
    return {
        "face_image": ("face.png", generate_capture(101, 1, "face"), "image/png"),
        "fingerprint_image": (
            "finger.png", generate_capture(101, 1, "fingerprint"), "image/png",
        ),
    }


def _data(cnie="TEST-201"):
    return {
        "first_name": "Test", "last_name": "Person", "cnie": cnie,
        "phone": "000000000", "email": "fake@example.test", "consent": "true",
    }


def test_enrollment_success_and_duplicate(context):
    http = context["http"]
    result = http.post("/enroll", data=_data(), files=_files())
    assert result.status_code == 201
    assert result.json()["status"] == "success"
    assert http.post("/enroll", data=_data(), files=_files()).status_code == 409
    assert http.get(f"/clients/{result.json()['client_id']}").json()["status"] == "active"
    assert len(http.get("/clients").json()) == 1


def test_consent_and_invalid_images(context):
    http = context["http"]
    assert http.post(
        "/enroll", data={**_data(), "consent": "false"}, files=_files(),
    ).status_code == 422
    bad = _files()
    bad["face_image"] = ("bad.png", b"not an image", "image/png")
    result = http.post("/enroll", data=_data(), files=bad)
    assert result.status_code == 422
    assert result.json()["detail"]["code"] == "INVALID_IMAGE"
    assert http.get("/clients").json() == []


def test_enrollment_returns_one_time_totp_uri(context):
    result = context["http"].post("/enroll", data=_data(), files=_files())
    assert result.status_code == 201
    uri = result.json()["totp_uri"]
    assert uri.startswith("otpauth://totp/")
    assert "secret=" in uri
    # The secret is never stored in clear text nor returned by a later read.
    client = context["http"].get(f"/clients/{result.json()['client_id']}").json()
    assert "totp_uri" not in client


def test_fail_closed_without_staff_auth(context):
    app.dependency_overrides.pop(get_actor)
    result = context["http"].post("/enroll", data=_data(), files=_files())
    assert result.status_code == 401
    assert result.headers.get("www-authenticate") == "Bearer"


def _balance_after_enrollment(context, cnie):
    result = context["http"].post("/enroll", data=_data(cnie), files=_files())
    assert result.status_code == 201, result.text
    return context["http"].get(f"/clients/{result.json()['client_id']}").json()


def test_demo_initial_balance_defaults_to_zero(context, monkeypatch):
    monkeypatch.delenv("DEMO_INITIAL_BALANCE", raising=False)
    body = _balance_after_enrollment(context, "TEST-BAL0")
    assert body["balance"] == "0.00"
    assert body["daily_limit"] == "2000.00"


def test_demo_initial_balance_is_applied(context, monkeypatch):
    monkeypatch.setenv("DEMO_INITIAL_BALANCE", "5000")
    body = _balance_after_enrollment(context, "TEST-BAL5")
    assert body["balance"] == "5000.00"
    assert body["daily_limit"] == "2000.00"
    account = context["db"].scalar(select(Account).where(Account.id == body["account_id"]))
    assert account.balance == Decimal("5000.00")


@pytest.mark.parametrize(
    "value", ["abc", "-1", "10.005", "NaN", "Infinity", "1e13", "5 000"],
)
def test_invalid_demo_initial_balance_refuses_enrollment(
    context, monkeypatch, caplog, value,
):
    monkeypatch.setenv("DEMO_INITIAL_BALANCE", value)
    http = context["http"]
    result = http.post("/enroll", data=_data("TEST-BADBAL"), files=_files())
    assert result.status_code == 500
    assert result.json()["detail"]["code"] == "server_misconfigured"
    assert "DEMO_INITIAL_BALANCE" in result.json()["detail"]["message"]
    assert http.get("/clients").json() == []  # nothing half-written
    assert "invalid DEMO_INITIAL_BALANCE" in caplog.text
    assert value not in caplog.text  # the rejected value is never logged


@pytest.mark.parametrize(
    ("value", "expected"),
    [("", "0.00"), ("0", "0.00"), ("-0", "0.00"), ("-0.00", "0.00"), ("5000.00", "5000.00"), ("12.5", "12.50"),
     ("999999999999.99", "999999999999.99")],
)
def test_demo_initial_balance_parsing(monkeypatch, value, expected):
    monkeypatch.setenv("DEMO_INITIAL_BALANCE", value)
    assert str(demo_initial_balance()) == expected
