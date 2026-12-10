"""E2-3: at most 3 biometric failures PER CLIENT in a window, then branch fallback."""

from datetime import datetime, timedelta, timezone
from decimal import Decimal

import pytest
from sqlalchemy import select

from backend.app.main import app
from backend.app.models import Account, AuditEvent, AuthChallenge, Client
from backend.app.security_boundary import Actor, get_actor
from backend.app.services.audit_service import verify_stored_chain
from backend.app.tests.test_enrollment import _data, _files
from backend.app.tests.test_verification import challenge, verify
from biometrics.evaluation.experiments import generate_capture

WRONG_FACE = generate_capture(155, 1, "face")


def _new_challenge(context, enrolled):
    return context["http"].post(
        "/auth/challenge", json={"identifier": enrolled["id"], "amount": "100.00"},
    )


def _assert_fallback(response, window=900):
    assert response.status_code == 429, response.text
    assert response.json() == {"detail": {
        "code": "fallback_required",
        "message": "Too many failed attempts: please visit a branch",
    }}
    assert 1 <= int(response.headers["retry-after"]) <= window


def _fail(context, enrolled, issued):
    result = verify(context, enrolled, issued, WRONG_FACE)
    assert result.status_code == 200
    assert result.json() == {"verification_id": None, "decision": "rejected", "totp_required": False}
    return result


def _events(db, client_id):
    return [
        event.event_type for event in db.scalars(
            select(AuditEvent).where(AuditEvent.subject_id == client_id)
            .order_by(AuditEvent.sequence)
        )
    ]


@pytest.mark.parametrize("split", [(3,), (2, 1), (1, 1, 1)])
def test_three_failures_over_one_to_three_challenges_require_fallback(context, enrolled, split):
    db = context["db"]
    for failures in split:
        issued = challenge(context, enrolled)
        for _ in range(failures):
            _fail(context, enrolled, issued)
    # The challenge that saw the 3rd failure is blocked, too.
    assert db.get(AuthChallenge, issued["challenge_id"]).status == "blocked"
    _assert_fallback(_new_challenge(context, enrolled))
    events = _events(db, enrolled["id"])
    assert events.count("verification_rejected") == 3
    assert events.count("client_blocked") == 1
    assert "challenge_blocked" in events
    assert events[-1] == "challenge_refused_fallback_required"
    client = db.get(Client, enrolled["id"])
    db.refresh(client)
    assert client.failed_verifications == 3
    assert verify_stored_chain(db)["valid"] is True


def test_outstanding_challenge_is_refused_once_the_client_is_blocked(context, enrolled):
    spare = challenge(context, enrolled)
    issued = challenge(context, enrolled)
    for _ in range(3):
        _fail(context, enrolled, issued)
    response = verify(context, enrolled, spare)
    _assert_fallback(response)
    assert context["db"].get(AuthChallenge, spare["challenge_id"]).status == "blocked"
    assert "verification_refused_fallback_required" in _events(context["db"], enrolled["id"])


def test_success_resets_the_counter(context, enrolled):
    issued = challenge(context, enrolled)
    _fail(context, enrolled, issued)
    _fail(context, enrolled, issued)
    accepted = verify(context, enrolled, issued)
    assert accepted.json()["decision"] == "accepted"
    assert set(accepted.json()) == {"verification_id", "decision", "totp_required"}
    issued = challenge(context, enrolled)
    _fail(context, enrolled, issued)
    _fail(context, enrolled, issued)
    assert _new_challenge(context, enrolled).status_code == 200  # 2 failures only


def test_block_lifts_after_the_window(context, enrolled):
    db = context["db"]
    issued = challenge(context, enrolled)
    for _ in range(3):
        _fail(context, enrolled, issued)
    _assert_fallback(_new_challenge(context, enrolled))
    client = db.get(Client, enrolled["id"])
    client.last_failed_at = datetime.now(timezone.utc) - timedelta(seconds=901)
    db.commit()
    assert _new_challenge(context, enrolled).status_code == 200
    # Old failures no longer count: one new failure is 1/3, not 4/3.
    issued = challenge(context, enrolled)
    _fail(context, enrolled, issued)
    db.refresh(client)
    assert client.failed_verifications == 1
    assert _new_challenge(context, enrolled).status_code == 200


def test_window_and_limit_are_configurable(context, enrolled, monkeypatch):
    monkeypatch.setenv("CLIENT_MAX_FAILED_VERIFICATIONS", "1")
    monkeypatch.setenv("CLIENT_FAILED_WINDOW_SECONDS", "60")
    _fail(context, enrolled, challenge(context, enrolled))
    _assert_fallback(_new_challenge(context, enrolled), window=60)


def test_client_a_blocked_does_not_block_client_b(context, enrolled):
    http = context["http"]
    issued = challenge(context, enrolled)
    for _ in range(3):
        _fail(context, enrolled, issued)
    _assert_fallback(_new_challenge(context, enrolled))
    other = http.post("/enroll", data=_data("TEST-OTHER-B"), files=_files())
    assert other.status_code == 201
    # E2-10: the balance is checked when the challenge is created; a fresh
    # demo account starts at DEMO_INITIAL_BALANCE (0.00 in tests).
    other_account = context["db"].scalar(select(Account).where(
        Account.client_id == other.json()["client_id"]
    ))
    other_account.balance = Decimal("500.00")
    context["db"].commit()
    response = http.post(
        "/auth/challenge", json={"identifier": other.json()["client_id"], "amount": "100.00"},
    )
    assert response.status_code == 200, response.text


def test_branch_fallback_still_possible_and_reactivation_resets(context, enrolled):
    http = context["http"]
    issued = challenge(context, enrolled)
    for _ in range(3):
        _fail(context, enrolled, issued)
    _assert_fallback(_new_challenge(context, enrolled))
    response = http.post("/withdrawals/alternative", json={
        "client_id": enrolled["id"], "account_id": enrolled["account"].id,
        "amount": "100.00", "idempotency_key": "blocked-fallback-1", "cnie_checked": True,
    })
    assert response.status_code == 200, response.text
    assert response.json()["status"] == "accepted"
    app.dependency_overrides[get_actor] = lambda: Actor(id="sup", role="supervisor")
    assert http.post(f"/accounts/{enrolled['account'].id}/reactivate").status_code == 200
    assert _new_challenge(context, enrolled).status_code == 200
    assert verify_stored_chain(context["db"])["valid"] is True


@pytest.mark.parametrize("detail", [
    (422, {"code": "TEMPLATE_INTEGRITY", "message": "x"}),
    (422, {"code": "SECRET_INTEGRITY", "message": "x"}),
    (422, {"code": "MODEL_ERROR", "message": "x"}),
    (503, {"code": "security_misconfigured", "message": "x"}),
])
def test_server_side_errors_do_not_count_against_the_client(
    context, enrolled, monkeypatch, detail,
):
    from fastapi import HTTPException

    from backend.app.services import withdrawal_service

    def broken(*args, **kwargs):
        raise HTTPException(*detail)

    monkeypatch.setattr(withdrawal_service, "verify", broken)
    issued = challenge(context, enrolled)
    for _ in range(3):
        assert verify(context, enrolled, issued).status_code == detail[0]
    # The per-challenge limit still applies, the client is not blocked.
    assert verify(context, enrolled, issued).status_code == 409
    client = context["db"].get(Client, enrolled["id"])
    context["db"].refresh(client)
    assert client.failed_verifications == 0
    assert _new_challenge(context, enrolled).status_code == 200


def test_capture_errors_count_against_the_client(context, enrolled):
    issued = challenge(context, enrolled)
    for _ in range(3):
        result = verify(context, enrolled, issued, b"not an image", b"not an image")
        assert result.status_code == 422
        assert result.json()["detail"]["code"] == "INVALID_IMAGE"
    _assert_fallback(_new_challenge(context, enrolled))


@pytest.mark.parametrize("name", ["CLIENT_MAX_FAILED_VERIFICATIONS", "CLIENT_FAILED_WINDOW_SECONDS"])
@pytest.mark.parametrize("value", ["0", "-1", "abc", "1.5"])
def test_invalid_limit_settings_fail_explicitly(context, enrolled, monkeypatch, caplog, name, value):
    issued = challenge(context, enrolled)
    monkeypatch.setenv(name, value)
    for response in (_new_challenge(context, enrolled), verify(context, enrolled, issued)):
        assert response.status_code == 500
        assert response.json()["detail"]["code"] == "server_misconfigured"
        assert response.json()["detail"]["message"] == "Server misconfiguration"
        assert name not in response.text
    assert "invalid CLIENT_* setting" in caplog.text
    assert name in caplog.text  # the server log says which variable
    assert f"={value}" not in caplog.text and f" {value}" not in caplog.text
