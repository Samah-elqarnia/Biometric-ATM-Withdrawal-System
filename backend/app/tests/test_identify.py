"""S-039 / R-081: POST /identify, 1:N identification (off by default, supervisor only)."""

import json

import pytest
from sqlalchemy import select

from backend.app.models import AuditEvent, BiometricTemplate, SubjectLink
from backend.app.routers import identification
from backend.app.tests.test_rbac_http import USERS
from backend.app.tests.test_security_flow import _enroll, _login, secure  # noqa: F401
from biometrics.config import FUSION_THRESHOLD
from biometrics.evaluation.experiments import generate_capture
from security.authorization.roles import Role

NOT_FOUND = {"code": "not_found", "message": "Route not found"}


@pytest.fixture(autouse=True)
def _limiter_reset():
    identification.IDENTIFY_LIMITER.reset()
    yield
    identification.IDENTIFY_LIMITER.reset()


@pytest.fixture
def enabled(monkeypatch):
    monkeypatch.setenv("ENABLE_IDENTIFICATION", "1")


def _files(face, fingerprint):
    return {
        "face_image": ("face.png", face, "image/png"),
        "fingerprint_image": ("finger.png", fingerprint, "image/png"),
    }


def _identify(http, headers, person):
    return http.post("/identify", headers=headers, files=_files(*person))


def _setup(secure, cnie="E2E-101", seed=301):
    http = secure["http"]
    agent = _login(http, USERS[Role.AGENT])
    enrolled = _enroll(http, agent, cnie=cnie, seed=seed)
    return enrolled, (enrolled["face"], enrolled["fingerprint"])


def _pseudonym(db, client_id):
    return db.scalar(select(SubjectLink.subject_id).where(SubjectLink.client_id == client_id))


@pytest.mark.parametrize("role", list(USERS))
def test_disabled_by_default_is_404_for_everyone(secure, role):
    http = secure["http"]
    enrolled, person = _setup(secure)
    for headers in (_login(http, USERS[role]), {}):
        response = _identify(http, headers, person)
        assert response.status_code == 404
        assert response.json()["detail"] == NOT_FOUND


@pytest.mark.parametrize("value", ["0", "false", "", "no"])
def test_flag_values_other_than_true_keep_it_disabled(secure, monkeypatch, value):
    monkeypatch.setenv("ENABLE_IDENTIFICATION", value)
    http = secure["http"]
    _, person = _setup(secure)
    response = _identify(http, _login(http, USERS[Role.SUPERVISOR]), person)
    assert response.status_code == 404


def test_supervisor_identifies_the_enrolled_subject(secure, enabled):
    http, db = secure["http"], secure["db"]
    enrolled, person = _setup(secure)
    response = _identify(http, _login(http, USERS[Role.SUPERVISOR]), person)
    assert response.status_code == 200, response.text
    body = response.json()
    assert set(body) == {"pseudonym", "score"}
    assert body["pseudonym"] == _pseudonym(db, enrolled["client_id"])
    assert body["pseudonym"] != enrolled["client_id"]
    assert isinstance(body["score"], float)
    assert FUSION_THRESHOLD <= body["score"] <= 1.0


def test_best_of_several_subjects_is_returned_without_a_list(secure, enabled):
    http, db = secure["http"], secure["db"]
    first, _ = _setup(secure, "E2E-101", 301)
    second, person = _setup(secure, "E2E-102", 302)
    other = _enroll(http, _login(http, USERS[Role.AGENT]), cnie="E2E-103", seed=303)
    response = _identify(http, _login(http, USERS[Role.SUPERVISOR]), person)
    assert response.status_code == 200
    assert response.json()["pseudonym"] == _pseudonym(db, second["client_id"])
    assert set(response.json()) == {"pseudonym", "score"}
    assert other and first


def test_unknown_biometrics_are_refused_without_detail(secure, enabled):
    http = secure["http"]
    _setup(secure)
    stranger = (generate_capture(999, 7, "face"), generate_capture(999, 7, "fingerprint"))
    response = _identify(http, _login(http, USERS[Role.SUPERVISOR]), stranger)
    assert response.status_code == 404
    assert response.json() == {"detail": {"code": "no_match", "message": "No match"}}


def test_empty_gallery_answers_like_no_match(secure, enabled):
    http = secure["http"]
    stranger = (generate_capture(999, 7, "face"), generate_capture(999, 7, "fingerprint"))
    response = _identify(http, _login(http, USERS[Role.SUPERVISOR]), stranger)
    assert response.status_code == 404
    assert response.json()["detail"]["code"] == "no_match"


@pytest.mark.parametrize("role", [Role.AGENT, Role.ADMIN, Role.AUDITOR])
def test_other_roles_are_forbidden(secure, enabled, role):
    http = secure["http"]
    _, person = _setup(secure)
    response = _identify(http, _login(http, USERS[role]), person)
    assert response.status_code == 403
    assert response.json()["detail"] == {
        "code": "authorization_failed",
        "message": "Permission 'identify_subject' required",
    }


def test_without_token_is_401(secure, enabled):
    http = secure["http"]
    _, person = _setup(secure)
    response = _identify(http, {}, person)
    assert response.status_code == 401
    assert response.json()["detail"]["code"] == "authentication_failed"


def test_an_atm_identity_cannot_identify(secure, enabled):
    from backend.app.tests.test_security_flow import _atm_headers

    http, atm = secure["http"], secure["atm"]
    _, person = _setup(secure)
    response = http.post(
        "/identify", headers=_atm_headers(atm.id, "POST", "/identify"), files=_files(*person))
    assert response.status_code == 401


def test_rate_limit_is_429_with_retry_after(secure, enabled):
    http = secure["http"]
    _, person = _setup(secure)
    headers = _login(http, USERS[Role.SUPERVISOR])
    for _ in range(identification.IDENTIFY_MAX_PER_WINDOW):
        assert _identify(http, headers, person).status_code == 200
    response = _identify(http, headers, person)
    assert response.status_code == 429
    assert response.json()["detail"]["code"] == "rate_limited"
    assert int(response.headers["Retry-After"]) >= 1


def test_failed_attempts_count_too(secure, enabled):
    http = secure["http"]
    _setup(secure)
    stranger = (generate_capture(999, 7, "face"), generate_capture(999, 7, "fingerprint"))
    headers = _login(http, USERS[Role.SUPERVISOR])
    for _ in range(identification.IDENTIFY_MAX_PER_WINDOW):
        assert _identify(http, headers, stranger).status_code == 404
    assert _identify(http, headers, stranger).status_code == 429


def test_audit_has_no_pii_and_no_biometric_data(secure, enabled):
    http, db = secure["http"], secure["db"]
    enrolled, person = _setup(secure)
    supervisor = _login(http, USERS[Role.SUPERVISOR])
    stranger = (generate_capture(999, 7, "face"), generate_capture(999, 7, "fingerprint"))
    assert _identify(http, supervisor, stranger).status_code == 404
    matched = _identify(http, supervisor, person)
    assert matched.status_code == 200
    events = list(db.scalars(
        select(AuditEvent).where(AuditEvent.event_type.like("identify_%"))
        .order_by(AuditEvent.sequence)))
    assert [e.event_type for e in events] == [
        "identify_attempt", "identify_attempt", "identify_match"]
    dump = json.dumps([
        [e.event_type, e.actor_id, e.subject_id, e.detail] for e in events])
    for forbidden in ("E2E", "Person", "E2E-101", "e2e@example.test", "000000000"):
        assert forbidden not in dump
    assert enrolled["client_id"] not in dump
    assert str(matched.json()["score"]) not in dump
    pseudonym = matched.json()["pseudonym"]
    assert pseudonym in events[2].detail
    assert all(pseudonym not in e.detail for e in events[:2])
    assert all(e.actor_id for e in events)
    assert secure["db"].scalar(select(BiometricTemplate.id)) not in dump


def test_deleted_client_is_never_matched(secure, enabled):
    http = secure["http"]
    enrolled, person = _setup(secure)
    supervisor = _login(http, USERS[Role.SUPERVISOR])
    assert http.delete(f"/clients/{enrolled['client_id']}", headers=supervisor).status_code == 200
    response = _identify(http, supervisor, person)
    assert response.status_code == 404
    assert response.json()["detail"]["code"] == "no_match"


def test_revoked_client_is_never_matched(secure, enabled):
    http, db = secure["http"], secure["db"]
    enrolled, person = _setup(secure)
    supervisor = _login(http, USERS[Role.SUPERVISOR])
    template_id = db.scalar(select(BiometricTemplate.id))
    assert http.delete(f"/templates/{template_id}", headers=supervisor).status_code == 200
    response = _identify(http, supervisor, person)
    assert response.status_code == 404
    assert response.json()["detail"]["code"] == "no_match"


def test_invalid_image_is_422(secure, enabled):
    http = secure["http"]
    _setup(secure)
    response = http.post(
        "/identify", headers=_login(http, USERS[Role.SUPERVISOR]),
        files=_files(b"not an image", b"not an image"))
    assert response.status_code == 422


def test_score_is_the_fused_score_and_decision_uses_existing_thresholds(secure, enabled, monkeypatch):
    """Below the fusion threshold the subject is refused even if the other gates pass."""
    from backend.app.services import biometric_service

    http = secure["http"]
    _, person = _setup(secure)
    real = biometric_service.verify_biometrics

    def low(*args):
        result = real(*args)
        return {**result, "final_score": FUSION_THRESHOLD - 0.01, "decision": "rejected"}

    monkeypatch.setattr(biometric_service, "verify_biometrics", low)
    response = _identify(http, _login(http, USERS[Role.SUPERVISOR]), person)
    assert response.status_code == 404
    assert response.json()["detail"]["code"] == "no_match"
