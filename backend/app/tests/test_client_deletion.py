"""S-042 / R-078 / R-085: client deletion (templates, links and TOTP removed, identity anonymised)."""

from sqlalchemy import select

from backend.app.main import app
from backend.app.models import (
    Account, AuditEvent, BiometricTemplate, Client, SubjectLink, TotpSecret,
)
from backend.app.security_boundary import Actor, get_actor
from backend.app.services.audit_service import verify_stored_chain
from backend.app.tests.test_verification import challenge, verify
from backend.app.tests.test_withdrawal import _post, _request

PII = ("Demo", "Only", "TEST-101", "000000000", "fake@example.test")


def _as_supervisor():
    app.dependency_overrides[get_actor] = lambda: Actor(id="supervisor", role="supervisor")


def _delete(context, enrolled):
    return context["http"].delete(f"/clients/{enrolled['id']}")


def test_deletion_removes_biometrics_links_totp_and_anonymises_identity(context, enrolled):
    db = context["db"]
    client_id = enrolled["id"]
    subject_id = db.scalar(
        select(SubjectLink.subject_id).where(SubjectLink.client_id == client_id)
    )
    _as_supervisor()
    response = _delete(context, enrolled)
    assert response.status_code == 200, response.text
    assert response.json() == {"status": "deleted"}

    db.expire_all()
    assert db.scalar(select(BiometricTemplate).where(
        BiometricTemplate.subject_id == subject_id)) is None
    assert db.scalar(select(SubjectLink).where(SubjectLink.client_id == client_id)) is None
    assert db.get(TotpSecret, client_id) is None
    client = db.get(Client, client_id)
    assert client is not None, "the row is kept for the foreign keys of the audit trail"
    assert client.status == "deleted"
    stored = " ".join([client.first_name, client.last_name, client.cnie, client.phone, client.email])
    assert not any(value in stored for value in PII)
    account = db.scalar(select(Account).where(Account.client_id == client_id))
    assert account.status == "suspended"


def test_anonymised_identity_is_not_the_original_and_frees_the_cnie(context, enrolled):
    db = context["db"]
    _as_supervisor()
    assert _delete(context, enrolled).status_code == 200
    db.expire_all()
    client = db.get(Client, enrolled["id"])
    assert client.cnie.startswith("deleted-") and "101" not in client.cnie
    # The same CNIE can be enrolled again: the unique value no longer holds it.
    again = context["http"].post("/enroll", data={
        "first_name": "New", "last_name": "Person", "cnie": "TEST-101",
        "phone": "111", "email": "new@example.test", "consent": "true",
    }, files={
        "face_image": ("face.png", enrolled["face"], "image/png"),
        "fingerprint_image": ("fingerprint.png", enrolled["fingerprint"], "image/png"),
    })
    assert again.status_code == 201, again.text


def test_deletion_is_idempotent_and_audited_once(context, enrolled):
    db = context["db"]
    _as_supervisor()
    first = _delete(context, enrolled)
    second = _delete(context, enrolled)
    assert first.status_code == second.status_code == 200
    assert second.json() == {"status": "deleted"}
    events = [e for e in db.scalars(select(AuditEvent)) if e.event_type == "client_deleted"]
    assert len(events) == 1


def test_deleting_a_revoked_client_works(context, enrolled):
    http, db = context["http"], context["db"]
    _as_supervisor()
    assert http.delete(f"/templates/{enrolled['template'].id}").status_code == 200
    assert _delete(context, enrolled).status_code == 200
    db.expire_all()
    assert db.get(Client, enrolled["id"]).status == "deleted"


def test_unknown_client_is_404_with_standard_error(context):
    _as_supervisor()
    response = context["http"].delete("/clients/does-not-exist")
    assert response.status_code == 404
    assert response.json()["detail"]["code"] == "client_not_found"


def test_only_a_supervisor_may_delete(context, enrolled):
    for role in ("agent", "auditor", "admin"):
        app.dependency_overrides[get_actor] = lambda role=role: Actor(id=role, role=role)
        response = _delete(context, enrolled)
        assert response.status_code == 403, (role, response.text)
        assert response.json()["detail"]["code"] == "authorization_failed"
    context["db"].expire_all()
    assert context["db"].get(Client, enrolled["id"]).status == "active"


def test_audit_event_has_no_personal_data_or_score_and_chain_stays_valid(context, enrolled):
    db = context["db"]
    _as_supervisor()
    assert _delete(context, enrolled).status_code == 200
    event = next(e for e in db.scalars(select(AuditEvent)) if e.event_type == "client_deleted")
    assert event.subject_id == enrolled["id"] and event.actor_id == "supervisor"
    text = f"{event.detail} {event.subject_id} {event.actor_id}".lower()
    assert not any(value.lower() in text for value in PII)
    assert "score" not in text
    subject_id_values = {s for s in db.scalars(select(SubjectLink.subject_id))}
    assert event.subject_id not in subject_id_values
    assert verify_stored_chain(db)["valid"] is True


def test_deleted_client_cannot_verify_or_withdraw_and_gets_the_usual_refusal(
    context, enrolled, sign,
):
    http = context["http"]
    issued = challenge(context, enrolled)
    verified = verify(context, enrolled, issued)
    assert verified.json()["decision"] == "accepted"
    payload = _request(context, enrolled)  # authorised before the deletion
    _as_supervisor()
    assert _delete(context, enrolled).status_code == 200

    unknown = http.post("/auth/challenge", json={"identifier": "no-such-client", "amount": "100"})
    refused = http.post("/auth/challenge", json={"identifier": enrolled["id"], "amount": "100"})
    # Same answer as an unknown client: nothing says "deleted".
    assert refused.status_code == unknown.status_code == 404
    assert refused.json()["detail"]["code"] == unknown.json()["detail"]["code"] == "client_not_found"
    assert _post(context, sign, payload).status_code in (403, 404, 409)
    context["db"].expire_all()
    account = context["db"].scalar(select(Account).where(Account.client_id == enrolled["id"]))
    assert str(account.balance) in ("1500.00", "1500.0000", "1500")


def test_deleted_client_cannot_be_reactivated(context, enrolled):
    _as_supervisor()
    assert _delete(context, enrolled).status_code == 200
    response = context["http"].post(f"/accounts/{enrolled['account'].id}/reactivate")
    assert response.status_code == 409
    assert response.json()["detail"]["code"] == "client_revoked"


def test_deletion_is_atomic_when_the_audit_cannot_be_written(context, enrolled, monkeypatch):
    db = context["db"]
    monkeypatch.delenv("AUDIT_HMAC_KEY")
    _as_supervisor()
    response = _delete(context, enrolled)
    assert response.status_code >= 400
    db.rollback()
    db.expire_all()
    assert db.get(Client, enrolled["id"]).status == "active"
    assert db.get(Client, enrolled["id"]).cnie == "TEST-101"
    assert db.get(TotpSecret, enrolled["id"]) is not None
    assert db.scalar(select(SubjectLink).where(SubjectLink.client_id == enrolled["id"]))
