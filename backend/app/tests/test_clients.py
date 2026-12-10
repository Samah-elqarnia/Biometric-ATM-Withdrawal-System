"""B2 / E2-8: client file exposes account and template ids, plus a paginated history."""

import base64
from datetime import datetime, timedelta, timezone
from decimal import Decimal

from backend.app.main import app
from backend.app.models import Client, Transaction
from backend.app.security_boundary import Actor, get_actor
from backend.app.tests.test_withdrawal import _post, _request

EXTRA_FIELDS = {
    "account_id", "account_number", "account_status", "balance",
    "daily_limit", "template_id", "template_status",
}
BASE_FIELDS = {
    "id", "first_name", "last_name", "cnie", "phone", "email", "status",
    "consent_at", "created_at",
}


def _bare_client(db, cnie, created_at=None):
    client = Client(
        first_name="No", last_name="Account", cnie=cnie, phone="000000000",
        email="fake@example.test", consent_at=datetime.now(timezone.utc),
        created_at=created_at or datetime.now(timezone.utc),
    )
    db.add(client)
    db.commit()
    return client


def _add_transactions(db, account_id, atm_id, count):
    base = datetime(2026, 1, 1, tzinfo=timezone.utc)
    for index in range(count):
        db.add(Transaction(
            account_id=account_id, atm_id=atm_id, amount=Decimal(10 + index),
            type="withdrawal", status="accepted", idempotency_key=f"hist-key-{index:04d}",
            created_at=base + timedelta(minutes=index),
        ))
    db.commit()


def test_client_file_exposes_account_and_template_ids(context, enrolled):
    http = context["http"]
    body = http.get(f"/clients/{enrolled['id']}").json()
    assert set(body) == BASE_FIELDS | EXTRA_FIELDS
    account, template = enrolled["account"], enrolled["template"]
    assert body["account_id"] == account.id
    assert body["account_number"] == account.account_number
    assert body["account_status"] == "active"
    assert body["balance"] == "1500.00"
    assert body["daily_limit"] == "700.00"
    assert body["template_id"] == template.id
    assert body["template_status"] == "active"
    # P2-001: the list masks the direct identifiers; the detail keeps them.
    listed = http.get("/clients").json()
    assert len(listed) == 1
    masked = listed[0]
    assert masked["id"] == body["id"]
    assert masked["cnie"] == "******01"
    assert masked["phone"] == "*******00"
    assert masked["email"] == "f***@example.test"
    assert body["cnie"] == "TEST-101" and body["email"] == "fake@example.test"
    # P2-002: dates are ISO 8601 in UTC, with an explicit Z.
    assert body["created_at"].endswith("Z") and body["consent_at"].endswith("Z")
    assert masked["account_id"] == body["account_id"] and masked["balance"] == body["balance"]
    # The ids returned are the ones the lifecycle routes expect.
    app.dependency_overrides[get_actor] = lambda: Actor(id="sup", role="supervisor")
    assert http.post(f"/accounts/{body['account_id']}/suspend").status_code == 200
    assert http.get(f"/clients/{enrolled['id']}").json()["account_status"] == "suspended"
    assert http.delete(f"/templates/{body['template_id']}").status_code == 200
    assert http.get(f"/clients/{enrolled['id']}").json()["template_status"] == "revoked"


def test_client_file_never_leaks_template_material(context, enrolled):
    http = context["http"]
    template = enrolled["template"]
    for text in (http.get(f"/clients/{enrolled['id']}").text, http.get("/clients").text):
        assert template.subject_id not in text
        for secret in (
            template.face_template, template.fingerprint_template,
            template.face_nonce, template.fingerprint_nonce,
        ):
            assert secret
            assert base64.b64encode(secret).decode() not in text
            assert secret.hex() not in text
        for key in ("subject_id", "face_template", "fingerprint_template", "nonce", "key_version"):
            assert key not in text


def test_client_without_account_or_template_has_null_fields(context):
    http, db = context["http"], context["db"]
    client = _bare_client(db, "TEST-NULL")
    body = http.get(f"/clients/{client.id}").json()
    assert all(body[key] is None for key in EXTRA_FIELDS)
    assert http.get("/clients").json()[0]["account_id"] is None


def test_unknown_client_is_404(context):
    http = context["http"]
    assert http.get("/clients/unknown").status_code == 404
    assert http.get("/clients/unknown/transactions").status_code == 404


def test_transactions_history_newest_first_with_pagination(context, enrolled):
    http, db = context["http"], context["db"]
    _add_transactions(db, enrolled["account"].id, context["atm"].id, 60)
    url = f"/clients/{enrolled['id']}/transactions"
    page = http.get(url).json()
    assert len(page) == 50  # default limit
    assert set(page[0]) == {"id", "amount", "type", "status", "atm_id", "created_at"}
    assert page[0]["amount"] == "69.00" and page[-1]["amount"] == "20.00"
    assert page[0]["atm_id"] == context["atm"].id
    dates = [row["created_at"] for row in page]
    assert dates == sorted(dates, reverse=True)
    rest = http.get(url, params={"limit": 50, "offset": 50}).json()
    assert [row["amount"] for row in rest] == [f"{10 + i}.00" for i in range(9, -1, -1)]
    assert not {row["id"] for row in rest} & {row["id"] for row in page}
    assert len(http.get(url, params={"limit": 200}).json()) == 60
    for params in ({"limit": 0}, {"limit": 201}, {"offset": -1}):
        assert http.get(url, params=params).status_code == 422


def test_transactions_history_only_shows_own_account(context, enrolled, sign):
    http, db = context["http"], context["db"]
    other = _bare_client(db, "TEST-OTHER")
    assert http.get(f"/clients/{other.id}/transactions").json() == []
    payload = _request(context, enrolled, "100.00")
    assert _post(context, sign, payload).status_code == 200
    history = http.get(f"/clients/{enrolled['id']}/transactions").json()
    assert [(row["amount"], row["status"], row["type"]) for row in history] == [
        ("100.00", "accepted", "withdrawal")
    ]
    assert http.get(f"/clients/{other.id}/transactions").json() == []


def test_client_list_pagination_is_optional(context):
    http, db = context["http"], context["db"]
    base = datetime(2026, 1, 1, tzinfo=timezone.utc)
    ids = [
        _bare_client(db, f"TEST-P{index}", base + timedelta(days=index)).id
        for index in range(5)
    ]
    newest_first = list(reversed(ids))
    assert [row["id"] for row in http.get("/clients").json()] == newest_first
    assert [
        row["id"] for row in http.get("/clients", params={"limit": 2, "offset": 1}).json()
    ] == newest_first[1:3]
    for params in ({"limit": 0}, {"limit": 201}, {"offset": -1}):
        assert http.get("/clients", params=params).status_code == 422


def test_history_requires_agent_role(context, enrolled):
    http = context["http"]
    app.dependency_overrides[get_actor] = lambda: Actor(id="admin", role="admin")
    assert http.get(f"/clients/{enrolled['id']}/transactions").status_code == 403
    assert http.get(f"/clients/{enrolled['id']}").status_code == 403
