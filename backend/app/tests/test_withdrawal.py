from decimal import Decimal

from backend.app.models import Transaction
from backend.app.main import app
from backend.app.security_boundary import get_supervisor_approval
from backend.app.tests.test_verification import challenge, verify


def _request(context, enrolled, amount="100.00"):
    issued = challenge(context, enrolled, amount)
    result = verify(context, enrolled, issued)
    assert result.json()["decision"] == "accepted"
    return {
        "client_id": enrolled["id"], "account_id": issued["account_id"],
        "challenge_id": issued["challenge_id"],
        "session_id": result.json()["verification_id"],
        "amount": amount, "idempotency_key": "single-withdrawal-key",
    }


def _post(context, sign, payload):
    return context["http"].post(
        "/withdrawals/authorize", json=payload,
        headers={"X-Transaction-Signature": sign(payload)},
    )


def test_debit_once_even_on_retry(context, enrolled, sign):
    payload = _request(context, enrolled)
    http, db = context["http"], context["db"]
    first = _post(context, sign, payload)
    second = _post(context, sign, payload)
    assert first.status_code == second.status_code == 200
    assert first.json()["transaction_id"] == second.json()["transaction_id"]
    db.refresh(enrolled["account"])
    assert enrolled["account"].balance == Decimal("1400.00")
    assert db.query(Transaction).count() == 1
    assert _post(context, sign, {**payload, "amount": "101.00"}).status_code == 409
    assert _post(
        context, sign, {**payload, "idempotency_key": "new-replay-key"},
    ).status_code == 409


def test_binding_account_balance_and_limit(context, enrolled, sign):
    payload = _request(context, enrolled, "200.00")
    assert _post(context, sign, {**payload, "amount": "201.00"}).status_code == 403
    assert _post(context, sign, {**payload, "account_id": "other"}).status_code == 404
    enrolled["account"].balance = Decimal("50.00")
    context["db"].commit()
    assert _post(context, sign, payload).status_code == 409
    enrolled["account"].balance = Decimal("1500.00")
    enrolled["account"].daily_limit = Decimal("100.00")
    context["db"].commit()
    assert _post(context, sign, payload).status_code == 409


def test_alternative_requires_two_actors_and_uses_same_rules(context, enrolled):
    http = context["http"]
    payload = {
        "client_id": enrolled["id"], "account_id": enrolled["account"].id,
        "amount": "100.00", "idempotency_key": "fallback-test-key",
        "cnie_checked": True,
    }
    assert http.post("/withdrawals/alternative", json={**payload, "cnie_checked": False}).status_code == 403
    accepted = http.post("/withdrawals/alternative", json=payload)
    assert accepted.status_code == 200, accepted.text
    assert accepted.json()["status"] == "accepted"
    assert http.post("/withdrawals/alternative", json=payload).json() == accepted.json()


def test_daily_limit_includes_prior_withdrawals(context, enrolled, sign):
    first = _request(context, enrolled, "400.00")
    assert _post(context, sign, first).status_code == 200
    # E2-10: 400 already spent + 400 > 700 is refused as soon as the second
    # challenge is created, before any biometric or TOTP step.
    second = context["http"].post(
        "/auth/challenge", json={"identifier": enrolled["id"], "amount": "400.00"},
    )
    assert second.status_code == 409, second.text
    assert second.json()["detail"]["code"] == "daily_limit_exceeded"
    context["db"].refresh(enrolled["account"])
    assert enrolled["account"].balance == Decimal("1100.00")


def test_alternative_fails_closed_without_supervisor_proof(context, enrolled):
    app.dependency_overrides.pop(get_supervisor_approval)
    result = context["http"].post("/withdrawals/alternative", json={
        "client_id": enrolled["id"], "account_id": enrolled["account"].id,
        "amount": "50.00", "idempotency_key": "fallback-blocked-key",
        "cnie_checked": True,
    })
    assert result.status_code == 401
