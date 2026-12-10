"""R-105: three consecutive TOTP failures lock the verification session."""

from decimal import Decimal

import pytest
from sqlalchemy import select

from backend.app.models import AuditEvent, AuthSession, Client
from backend.app.routers import auth
from backend.app.services.audit_service import verify_stored_chain
from backend.app.tests.test_verification import challenge, verify
from security.rate_limiting.limiter import RateLimiter
from security.totp.totp_service import totp


@pytest.fixture(autouse=True)
def fresh_limiter(monkeypatch):
    monkeypatch.setattr(auth, "TOTP_LIMITER", RateLimiter(limit=5, window_seconds=60))
    monkeypatch.setattr(auth, "_TOTP_AUDITED", {})


def _session(context, enrolled):
    # E2-10: a 1000.00 challenge needs a daily limit of at least 1000.00.
    enrolled["account"].daily_limit = Decimal("2000.00")
    context["db"].commit()
    issued = challenge(context, enrolled, "1000.00")
    result = verify(context, enrolled, issued)
    assert result.json()["totp_required"] is True
    return result.json()["verification_id"]


def _wrong_code(enrolled):
    good = totp(enrolled["totp_secret"])
    return "000000" if good != "000000" else "111111"


def _post(context, session_id, code):
    return context["http"].post("/auth/totp/verify", json={"session_id": session_id, "code": code})


def _events(db, kind):
    return [e for e in db.scalars(select(AuditEvent).order_by(AuditEvent.sequence))
            if e.event_type == kind]


def test_first_two_failures_keep_the_usual_401(context, enrolled):
    session_id = _session(context, enrolled)
    for _ in range(2):
        response = _post(context, session_id, _wrong_code(enrolled))
        assert response.status_code == 401
    assert context["db"].get(AuthSession, session_id).status == "verified"
    assert _events(context["db"], "totp_session_locked") == []


def test_third_failure_locks_the_session_with_fallback_required(context, enrolled):
    db = context["db"]
    session_id = _session(context, enrolled)
    for _ in range(2):
        assert _post(context, session_id, _wrong_code(enrolled)).status_code == 401
    third = _post(context, session_id, _wrong_code(enrolled))
    assert third.status_code == 429
    assert third.json()["detail"]["code"] == "fallback_required"
    assert set(third.json()["detail"]) == {"code", "message"}
    assert int(third.headers["retry-after"]) >= 1
    db.expire_all()
    assert db.get(AuthSession, session_id).status == "blocked"
    events = _events(db, "totp_session_locked")
    assert len(events) == 1 and events[0].subject_id == enrolled["id"]
    assert events[0].detail == session_id
    assert verify_stored_chain(db)["valid"] is True


def test_locked_session_refuses_even_the_right_code(context, enrolled):
    session_id = _session(context, enrolled)
    for _ in range(3):
        _post(context, session_id, _wrong_code(enrolled))
    response = _post(context, session_id, totp(enrolled["totp_secret"]))
    assert response.status_code == 429
    assert response.json()["detail"]["code"] == "fallback_required"
    assert int(response.headers["retry-after"]) >= 1
    assert len(_events(context["db"], "totp_session_locked")) == 1


def test_lock_directs_the_client_to_the_branch_for_new_challenges(context, enrolled):
    session_id = _session(context, enrolled)
    for _ in range(3):
        _post(context, session_id, _wrong_code(enrolled))
    again = context["http"].post(
        "/auth/challenge", json={"identifier": enrolled["id"], "amount": "100.00"},
    )
    assert again.status_code == 429
    assert again.json()["detail"]["code"] == "fallback_required"


def test_a_success_before_the_third_failure_does_not_lock(context, enrolled):
    session_id = _session(context, enrolled)
    for _ in range(2):
        assert _post(context, session_id, _wrong_code(enrolled)).status_code == 401
    ok = _post(context, session_id, totp(enrolled["totp_secret"]))
    assert ok.status_code == 200 and ok.json()["verified"] is True
    assert _events(context["db"], "totp_session_locked") == []


def test_failures_of_another_session_do_not_count(context, enrolled):
    first = _session(context, enrolled)
    for _ in range(2):
        _post(context, first, _wrong_code(enrolled))
    second = _session(context, enrolled)
    assert _post(context, second, _wrong_code(enrolled)).status_code == 401
    assert context["db"].get(AuthSession, second).status == "verified"


def test_five_per_minute_limit_still_applies_on_other_sessions(context, monkeypatch):
    http = context["http"]
    for _ in range(5):
        assert http.post("/auth/totp/verify",
                         json={"session_id": "s-x", "code": "000000"}).status_code == 404
    response = http.post("/auth/totp/verify", json={"session_id": "s-x", "code": "000000"})
    assert response.status_code == 429
    assert response.json()["detail"]["code"] == "rate_limited"


def test_lock_event_has_no_secret_code_or_score(context, enrolled):
    session_id = _session(context, enrolled)
    wrong = _wrong_code(enrolled)
    for _ in range(3):
        _post(context, session_id, wrong)
    for event in _events(context["db"], "totp_session_locked") + _events(context["db"], "totp_failed"):
        assert enrolled["totp_secret"] not in event.detail and wrong not in event.detail
        assert "score" not in event.detail.lower()
