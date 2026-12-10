"""E2-6: refused withdrawals are audited. E2-7: pseudonym never next to client id."""

from decimal import Decimal

from sqlalchemy import select

from backend.app.main import app
from backend.app.models import AuditEvent, AuthChallenge
from backend.app.security_boundary import Actor, get_actor
from backend.app.services.audit_service import verify_stored_chain
from backend.app.tests.test_verification import challenge, verify
from backend.app.tests.test_withdrawal import _post, _request
from biometrics.evaluation.experiments import generate_capture


def _refusals(db):
    return [
        event for event in db.scalars(
            select(AuditEvent).order_by(AuditEvent.sequence)
        ) if event.event_type == "withdrawal_refused"
    ]


def _assert_last_refusal(db, kind, code, reference, client_id):
    event = _refusals(db)[-1]
    assert event.detail == f"{kind}:{code}:{reference}"
    assert event.subject_id == client_id
    return event


def test_each_atm_refusal_is_audited_with_its_code(context, enrolled, sign):
    http, db = context["http"], context["db"]
    account, client_id, atm_id = enrolled["account"], enrolled["id"], context["atm"].id

    def refused(payload, status, code):
        response = _post(context, sign, payload)
        assert response.status_code == status, response.text
        assert response.json()["detail"]["code"] == code
        event = _assert_last_refusal(db, "withdrawal", code, payload["challenge_id"], client_id)
        assert event.actor_id == atm_id
        # Nothing was debited or consumed by the refused attempt.
        db.refresh(account)
        assert account.balance == Decimal("1500.00")
        assert db.get(AuthChallenge, payload["challenge_id"]).status == "verified"

    payload = _request(context, enrolled, "200.00")
    refused({**payload, "amount": "201.00"}, 403, "transaction_binding_mismatch")

    account.balance = Decimal("50.00")
    db.commit()
    response = _post(context, sign, payload)
    assert response.status_code == 409
    _assert_last_refusal(db, "withdrawal", "insufficient_balance", payload["challenge_id"], client_id)
    account.balance = Decimal("1500.00")
    db.commit()

    # E2-10: a challenge above the daily limit is refused at creation, so the
    # debit-time refusal needs a limit that drops after the challenge exists.
    limit_payload = {
        **_request(context, enrolled, "300.00"), "idempotency_key": "limit-key-01",
    }
    account.daily_limit = Decimal("250.00")
    db.commit()
    refused(limit_payload, 409, "daily_limit_exceeded")

    account.daily_limit = Decimal("1500.00")
    db.commit()
    high = {**_request(context, enrolled, "1000.00"), "idempotency_key": "totp-key-0001"}
    refused(high, 403, "totp_required")
    account.daily_limit = Decimal("700.00")
    db.commit()

    account.status = "suspended"
    db.commit()
    refused(payload, 403, "account_not_active")
    account.status = "active"
    db.commit()

    assert _post(context, sign, payload).status_code == 200
    refused_again = {**payload, "idempotency_key": "replayed-challenge"}
    response = _post(context, sign, refused_again)
    assert response.status_code == 409
    _assert_last_refusal(
        db, "withdrawal", "challenge_used_or_expired", payload["challenge_id"], client_id,
    )
    response = _post(context, sign, {**payload, "amount": "150.00"})
    assert response.status_code == 409
    _assert_last_refusal(
        db, "withdrawal", "idempotency_key_reused", payload["challenge_id"], client_id,
    )

    refusals = _refusals(db)
    assert len(refusals) == 7
    for event in refusals:
        # Exactly kind:code:challenge id -- no amount, no score.
        kind, code, reference = event.detail.split(":")
        assert kind == "withdrawal" and reference == db.get(AuthChallenge, reference).id
    chain = verify_stored_chain(db)
    assert chain["valid"] is True
    assert chain["checked"] == db.query(AuditEvent).count()


def test_alternative_refusals_are_audited(context, enrolled):
    http, db = context["http"], context["db"]
    payload = {
        "client_id": enrolled["id"], "account_id": enrolled["account"].id,
        "amount": "100.00", "idempotency_key": "fallback-refusal-1", "cnie_checked": True,
    }
    response = http.post("/withdrawals/alternative", json={**payload, "cnie_checked": False})
    assert response.status_code == 403
    event = _assert_last_refusal(
        db, "alternative", "supervisor_approval_required", payload["idempotency_key"],
        enrolled["id"],
    )
    assert event.actor_id == context["agent"].id
    response = http.post("/withdrawals/alternative", json={**payload, "amount": "5000.00"})
    assert response.status_code == 409
    _assert_last_refusal(
        db, "alternative", "insufficient_balance", payload["idempotency_key"], enrolled["id"],
    )
    assert http.post("/withdrawals/alternative", json=payload).status_code == 200
    assert verify_stored_chain(db)["valid"] is True
    # Event naming (G9): the executed fallback is "withdrawal_alternative".
    executed = db.scalars(select(AuditEvent).where(
        AuditEvent.event_type == "withdrawal_alternative")).all()
    assert len(executed) == 1 and executed[0].subject_id == enrolled["id"]


def test_executed_withdrawal_event_names_are_stable():
    """G9: no more "withdrawal_withdrawal" built from the transaction type."""
    from backend.app.services.withdrawal_service import EXECUTED_EVENTS

    assert EXECUTED_EVENTS == {
        "withdrawal": "withdrawal_executed", "alternative": "withdrawal_alternative",
    }


def test_unknown_account_refusal_has_no_subject(context, enrolled, sign):
    payload = _request(context, enrolled)
    assert _post(context, sign, {**payload, "account_id": "other"}).status_code == 404
    event = _refusals(context["db"])[-1]
    assert event.detail == f"withdrawal:account_not_found:{payload['challenge_id']}"
    assert event.subject_id is None


def test_pseudonym_and_client_id_never_in_the_same_event(context, enrolled, sign):
    http, db = context["http"], context["db"]
    pseudonym, client_id = enrolled["template"].subject_id, enrolled["id"]
    wrong = generate_capture(155, 1, "face"), generate_capture(155, 1, "fingerprint")
    issued = challenge(context, enrolled)
    assert verify(context, enrolled, issued, *wrong).json()["decision"] == "rejected"
    payload = _request(context, enrolled)
    assert _post(context, sign, payload).status_code == 200
    app.dependency_overrides[get_actor] = lambda: Actor(id="sup", role="supervisor")
    files = {
        "face_image": ("face.png", enrolled["face"], "image/png"),
        "fingerprint_image": ("finger.png", enrolled["fingerprint"], "image/png"),
    }
    template_id = enrolled["template"].id
    assert http.put(f"/templates/{template_id}", files=files).status_code == 200
    assert http.delete(f"/templates/{template_id}").status_code == 200

    events = list(db.scalars(select(AuditEvent).order_by(AuditEvent.sequence)))
    types = {event.event_type for event in events}
    assert {
        "enrollment_created", "challenge_issued", "verification_rejected",
        "verification_accepted", "withdrawal_executed", "template_updated",
        "template_revoked",
    } <= types
    for event in events:
        fields = " ".join(
            value or "" for value in (event.actor_id, event.subject_id, event.detail)
        )
        assert not (pseudonym in fields and client_id in fields), event.event_type
        # Convention: the pseudonym never reaches the journal at all.
        assert pseudonym not in fields, event.event_type
    client_events = {
        event.event_type for event in events if event.subject_id == client_id
    }
    assert client_events >= types - {"withdrawal_refused"}
    assert verify_stored_chain(db)["valid"] is True


def test_audit_failure_keeps_the_original_refusal(context, enrolled, sign, monkeypatch, caplog):
    """If the refusal cannot be audited, the client still gets the real reason."""
    from security.errors import SecurityConfigurationError

    from backend.app.services import withdrawal_service

    db = context["db"]
    payload = _request(context, enrolled, "200.00")
    before = db.query(AuditEvent).count()

    def broken_record(*args, **kwargs):
        raise SecurityConfigurationError("AUDIT_HMAC_KEY missing")

    monkeypatch.setattr(withdrawal_service, "record", broken_record)
    enrolled["account"].balance = Decimal("50.00")
    db.commit()
    response = _post(context, sign, payload)
    assert response.status_code == 409
    assert response.json()["detail"]["code"] == "insufficient_balance"
    response = context["http"].post("/withdrawals/alternative", json={
        "client_id": enrolled["id"], "account_id": enrolled["account"].id,
        "amount": "100.00", "idempotency_key": "fallback-audit-down", "cnie_checked": False,
    })
    assert response.status_code == 403
    assert response.json()["detail"]["code"] == "supervisor_approval_required"
    assert db.query(AuditEvent).count() == before
    assert "Could not audit a refused withdrawal (insufficient_balance)" in caplog.text
    assert "Could not audit a refused alternative" in caplog.text
    db.refresh(enrolled["account"])
    assert enrolled["account"].balance == Decimal("50.00")
