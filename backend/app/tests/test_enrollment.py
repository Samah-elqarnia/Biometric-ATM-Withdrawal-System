from backend.app.main import app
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
