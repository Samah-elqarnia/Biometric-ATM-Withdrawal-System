"""End-to-end security flow: no dependency overrides except the database.

Exercises the real JWT authentication, the HMAC-signed ATM requests, the
transaction signature, the TOTP second factor and the audit chain together.
"""

import hashlib
import hmac
import json
import os
import secrets
import time
from decimal import Decimal
from urllib.parse import parse_qs, urlparse

import httpx
import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, select
from sqlalchemy.orm import Session
from sqlalchemy.pool import StaticPool

from backend.app.database.base import Base
from backend.app.database.connection import get_db
from backend.app.main import app
from backend.app.models import (
    Account, AtmDevice, BiometricTemplate, SubjectLink, TotpSecret, Transaction, User,
)
from biometrics.evaluation.experiments import generate_capture
from security.anti_replay.nonce_manager import ATM_NONCES
from security.authentication.atm_auth import sign_request
from security.authentication.password_hashing import hash_password
from security.totp.totp_service import totp
from security.transaction_security.transaction_integrity import (
    sign_digest, transaction_digest,
)

ATM_SECRET = "e2e-atm-secret-0123456789abcdef0123456789abcdef"
PASSWORD = "e2e-staff-password-1234"


@pytest.fixture
def secure():
    engine = create_engine(
        "sqlite+pysqlite://", connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    Base.metadata.create_all(engine)
    db = Session(engine, expire_on_commit=False)
    atm = AtmDevice(name="E2E-ATM")
    db.add(atm)
    for username, role in (
        ("agent-e2e", "agent"),
        ("supervisor-e2e", "supervisor"),
        ("admin-e2e", "admin"),
        ("auditor-e2e", "auditor"),
    ):
        db.add(User(username=username, role=role, password_hash=hash_password(PASSWORD)))
    db.commit()
    os.environ["ATM_KEYS"] = json.dumps({atm.id: ATM_SECRET})
    ATM_NONCES.reset()

    def override():
        yield db

    app.dependency_overrides[get_db] = override
    with TestClient(app) as http:
        http.auth = _SignAtmRequests()
        yield {"http": http, "db": db, "atm": atm}
    app.dependency_overrides.clear()
    ATM_NONCES.reset()
    db.close()
    engine.dispose()


def _login(http, username, password=PASSWORD):
    response = http.post("/auth/login", json={"username": username, "password": password})
    assert response.status_code == 200, response.text
    return {"Authorization": f"Bearer {response.json()['access_token']}"}


PENDING_SIGNATURE = "pending-body-signature"


class _SignAtmRequests(httpx.Auth):
    """Sign, at send time, the exact body bytes (multipart boundaries are random)."""

    def auth_flow(self, request):
        if request.headers.get("X-ATM-Signature") == PENDING_SIGNATURE:
            request.headers["X-ATM-Signature"] = sign_request(
                ATM_SECRET, request.headers["X-ATM-ID"],
                request.headers["X-ATM-Timestamp"], request.headers["X-ATM-Nonce"],
                request.method, request.url.path, request.read(),
            )
        yield request


def _atm_headers(atm_id, method, path, *, nonce=None, timestamp=None, body=None):
    """ATM headers; the signature covers the sent body unless ``body`` pins other bytes."""
    timestamp = int(time.time()) if timestamp is None else timestamp
    nonce = nonce or secrets.token_urlsafe(24)
    signature = PENDING_SIGNATURE if body is None else sign_request(
        ATM_SECRET, atm_id, timestamp, nonce, method, path, body)
    return {
        "X-ATM-ID": atm_id,
        "X-ATM-Timestamp": str(timestamp),
        "X-ATM-Nonce": nonce,
        "X-ATM-Signature": signature,
    }


def _enroll(http, agent, cnie="E2E-101", seed=301):
    face = generate_capture(seed, 7, "face")
    fingerprint = generate_capture(seed, 7, "fingerprint")
    response = http.post("/enroll", headers=agent, data={
        "first_name": "E2E", "last_name": "Person", "cnie": cnie,
        "phone": "000000000", "email": "e2e@example.test", "consent": "true",
    }, files={
        "face_image": ("face.png", face, "image/png"),
        "fingerprint_image": ("finger.png", fingerprint, "image/png"),
    })
    assert response.status_code == 201, response.text
    secret = parse_qs(urlparse(response.json()["totp_uri"]).query)["secret"][0]
    return {"client_id": response.json()["client_id"], "face": face,
            "fingerprint": fingerprint, "totp_secret": secret}


def _fund(db, client_id, balance="5000.00", limit="5000.00"):
    account = db.scalar(select(Account).where(Account.client_id == client_id))
    account.balance = Decimal(balance)
    account.daily_limit = Decimal(limit)
    db.commit()
    return account


def _authorize(http, atm, payload, signed=None):
    """Send ``payload`` signed over ``signed`` (the untampered body by default)."""
    signed = payload if signed is None else signed
    digest = transaction_digest(
        kind="withdrawal", client_id=signed["client_id"],
        account_id=signed["account_id"], amount=signed["amount"],
        idempotency_key=signed["idempotency_key"], session_id=signed["session_id"],
        challenge_id=signed["challenge_id"], atm_id=atm.id,
    )
    headers = _atm_headers(atm.id, "POST", "/withdrawals/authorize")
    headers["X-Transaction-Signature"] = sign_digest(ATM_SECRET, digest)
    return http.post("/withdrawals/authorize", json=payload, headers=headers)


def test_staff_jwt_rbac_and_audit_integrity(secure):
    http, db = secure["http"], secure["db"]
    assert http.get("/clients").status_code == 401
    assert http.get("/clients", headers={"Authorization": "Bearer forged"}).status_code == 401

    agent = _login(http, "agent-e2e")
    assert http.get("/clients", headers=agent).status_code == 200
    assert http.get("/audit/events", headers=agent).status_code == 403
    assert http.get("/audit/integrity", headers=agent).status_code == 403

    assert http.post("/auth/login", json={
        "username": "agent-e2e", "password": "not-the-password",
    }).status_code == 401

    # E3-2: the audit trail is read by the auditor, not by the technical admin.
    admin = _login(http, "admin-e2e")
    assert http.get("/audit/events", headers=admin).status_code == 403
    auditor = _login(http, "auditor-e2e")
    events = http.get("/audit/events", headers=auditor)
    assert events.status_code == 200
    types = [event["event_type"] for event in events.json()]
    assert "staff_login" in types
    assert "staff_login_failed" in types
    integrity = http.get("/audit/integrity", headers=auditor).json()
    assert integrity["valid"] is True
    assert integrity["checked"] >= 3


def test_atm_signature_replay_and_clock_skew(secure):
    http, atm = secure["http"], secure["atm"]
    body = {"identifier": "unknown-client", "amount": "10.00"}

    headers = _atm_headers(atm.id, "POST", "/auth/challenge")
    # 404 proves the signature itself was accepted.
    assert http.post("/auth/challenge", json=body, headers=headers).status_code == 404
    assert http.post("/auth/challenge", json=body, headers=headers).status_code == 409

    forged = _atm_headers(atm.id, "POST", "/auth/challenge")
    forged["X-ATM-Signature"] = "0" * 64
    assert http.post("/auth/challenge", json=body, headers=forged).status_code == 401

    stale = _atm_headers(atm.id, "POST", "/auth/challenge",
                         timestamp=int(time.time()) - 3600)
    assert http.post("/auth/challenge", json=body, headers=stale).status_code == 401

    assert http.post("/auth/challenge", json=body).status_code == 401


def test_atm_signature_covers_the_body_and_the_handler_still_reads_it(secure):
    """E3-5: signed JSON reaches the handler; any other body or the old format is refused."""
    http, atm = secure["http"], secure["atm"]
    path = "/auth/challenge"
    sent = json.dumps({"identifier": "unknown-client", "amount": "10.00"}).encode()
    json_type = {"Content-Type": "application/json"}

    ok = _atm_headers(atm.id, "POST", path, body=sent) | json_type
    # 404 (unknown client) comes from the handler, which parsed the signed JSON body.
    assert http.post(path, content=sent, headers=ok).status_code == 404

    tampered = json.dumps({"identifier": "unknown-client", "amount": "9999.00"}).encode()
    headers = _atm_headers(atm.id, "POST", path, body=sent) | json_type
    response = http.post(path, content=tampered, headers=headers)
    assert response.status_code == 401
    assert response.json()["detail"]["message"] == "Invalid ATM authentication"

    # Old five-field format: refused, even with a valid nonce and timestamp.
    nonce, timestamp = secrets.token_urlsafe(24), int(time.time())
    legacy = hmac.new(
        ATM_SECRET.encode(), "\n".join([atm.id, str(timestamp), nonce, "POST", path]).encode(),
        hashlib.sha256,
    ).hexdigest()
    old = {"X-ATM-ID": atm.id, "X-ATM-Timestamp": str(timestamp), "X-ATM-Nonce": nonce,
           "X-ATM-Signature": legacy} | json_type
    assert http.post(path, content=sent, headers=old).status_code == 401

    # Empty body: signed over sha256(b""), reaches the handler (422: body required).
    empty = _atm_headers(atm.id, "POST", path, body=b"")
    assert http.post(path, headers=empty).status_code == 422


def test_unknown_atm_and_forged_signature_get_identical_responses(secure):
    """E3-13: an attacker cannot tell whether an ATM id exists."""
    http, atm = secure["http"], secure["atm"]
    body = {"identifier": "unknown-client", "amount": "10.00"}
    unknown = _atm_headers("00000000-0000-0000-0000-000000000000", "POST", "/auth/challenge")
    forged = _atm_headers(atm.id, "POST", "/auth/challenge")
    forged["X-ATM-Signature"] = "0" * 64
    responses = [http.post("/auth/challenge", json=body, headers=h) for h in (unknown, forged)]
    for response in responses:
        assert response.status_code == 401
        assert response.json() == {"detail": {
            "code": "authentication_failed", "message": "Invalid ATM authentication",
        }}
    assert responses[0].headers.get("www-authenticate") == responses[1].headers.get("www-authenticate")
    # Missing headers keep their own message (it reveals nothing about a device).
    missing = http.post("/auth/challenge", json=body)
    assert missing.json()["detail"]["message"] == "Missing ATM authentication headers"
    # The refused forged request did not burn its nonce: signed properly, it passes.
    retry = dict(forged)
    retry["X-ATM-Signature"] = _atm_headers(
        atm.id, "POST", "/auth/challenge", nonce=forged["X-ATM-Nonce"],
        timestamp=int(forged["X-ATM-Timestamp"]),
    )["X-ATM-Signature"]
    assert http.post("/auth/challenge", json=body, headers=retry).status_code == 404


def test_high_value_withdrawal_needs_totp_and_a_signed_transaction(secure):
    http, db, atm = secure["http"], secure["db"], secure["atm"]
    agent = _login(http, "agent-e2e")
    client = _enroll(http, agent)
    account = _fund(db, client["client_id"])

    challenge = http.post("/auth/challenge", json={
        "identifier": client["client_id"], "amount": "1000.00",
    }, headers=_atm_headers(atm.id, "POST", "/auth/challenge")).json()

    verification = http.post(
        "/verify",
        data={"client_id": client["client_id"], "challenge_id": challenge["challenge_id"]},
        files={
            "face_image": ("face.png", client["face"], "image/png"),
            "fingerprint_image": ("finger.png", client["fingerprint"], "image/png"),
        },
        headers=_atm_headers(atm.id, "POST", "/verify"),
    )
    assert verification.status_code == 200, verification.text
    assert verification.json()["decision"] == "accepted"
    assert verification.json()["totp_required"] is True
    session_id = verification.json()["verification_id"]

    payload = {
        "client_id": client["client_id"], "account_id": account.id,
        "amount": "1000.00", "challenge_id": challenge["challenge_id"],
        "session_id": session_id, "idempotency_key": "e2e-high-value-key",
    }
    # The correct biometric was accepted, but money must not move without TOTP.
    assert _authorize(http, atm, payload).status_code == 403

    code = totp(client["totp_secret"])
    wrong = str((int(code) + 1) % 1_000_000).zfill(6)
    assert http.post("/auth/totp/verify", json={"session_id": session_id, "code": wrong},
                     headers=_atm_headers(atm.id, "POST", "/auth/totp/verify")).status_code == 401
    assert http.post("/auth/totp/verify", json={"session_id": session_id, "code": code},
                     headers=_atm_headers(atm.id, "POST", "/auth/totp/verify")).json()["verified"] is True
    replay = http.post("/auth/totp/verify", json={"session_id": session_id, "code": code},
                       headers=_atm_headers(atm.id, "POST", "/auth/totp/verify"))
    assert replay.status_code == 409

    tampered = {**payload, "amount": "1100.00"}
    # The ATM signed 1000.00; a body modified in transit must not verify.
    assert _authorize(http, atm, tampered, signed=payload).status_code == 422

    accepted = _authorize(http, atm, payload)
    assert accepted.status_code == 200, accepted.text
    assert accepted.json()["status"] == "accepted"
    db.refresh(account)
    assert account.balance == Decimal("4000.00")

    repeated = _authorize(http, atm, payload)
    assert repeated.status_code == 200
    assert repeated.json()["transaction_id"] == accepted.json()["transaction_id"]
    db.refresh(account)
    assert account.balance == Decimal("4000.00")
    assert db.query(Transaction).count() == 1


def test_modified_ciphertext_is_refused(secure):
    http, db, atm = secure["http"], secure["db"], secure["atm"]
    agent = _login(http, "agent-e2e")
    client = _enroll(http, agent, cnie="E2E-102", seed=302)
    _fund(db, client["client_id"], balance="500.00", limit="500.00")

    link = db.scalar(select(SubjectLink).where(SubjectLink.client_id == client["client_id"]))
    template = db.scalar(select(BiometricTemplate).where(
        BiometricTemplate.subject_id == link.subject_id
    ))
    tampered = bytearray(template.face_template)
    tampered[-1] ^= 0x01
    template.face_template = bytes(tampered)
    db.commit()

    challenge = http.post("/auth/challenge", json={
        "identifier": client["client_id"], "amount": "100.00",
    }, headers=_atm_headers(atm.id, "POST", "/auth/challenge")).json()
    response = http.post(
        "/verify",
        data={"client_id": client["client_id"], "challenge_id": challenge["challenge_id"]},
        files={
            "face_image": ("face.png", client["face"], "image/png"),
            "fingerprint_image": ("finger.png", client["fingerprint"], "image/png"),
        },
        headers=_atm_headers(atm.id, "POST", "/verify"),
    )
    assert response.status_code == 422
    assert response.json()["detail"]["code"] == "TEMPLATE_INTEGRITY"


def test_totp_secret_is_stored_encrypted(secure):
    http, db = secure["http"], secure["db"]
    agent = _login(http, "agent-e2e")
    client = _enroll(http, agent, cnie="E2E-103", seed=303)
    secret_row = db.get(TotpSecret, client["client_id"])
    assert secret_row is not None
    assert client["totp_secret"].encode() not in bytes(secret_row.ciphertext)
    assert secret_row.key_version


def test_supervisor_approval_is_bound_to_one_operation(secure):
    http, db = secure["http"], secure["db"]
    agent = _login(http, "agent-e2e")
    supervisor = _login(http, "supervisor-e2e")
    client = _enroll(http, agent, cnie="E2E-104", seed=304)
    account = _fund(db, client["client_id"], balance="500.00", limit="500.00")

    payload = {
        "client_id": client["client_id"], "account_id": account.id,
        "amount": "100.00", "idempotency_key": "e2e-fallback-key",
        "cnie_checked": True,
    }
    assert http.post("/auth/approval", json=payload, headers=agent).status_code == 403
    approval = http.post("/auth/approval", json=payload, headers=supervisor)
    assert approval.status_code == 200, approval.text
    headers = {**agent, "X-Supervisor-Approval": approval.json()["approval_token"]}

    accepted = http.post("/withdrawals/alternative", json=payload, headers=headers)
    assert accepted.status_code == 200, accepted.text

    # E3-6: the same approval is single use, even for the same operation.
    replay = http.post("/withdrawals/alternative", json=payload, headers=headers)
    assert replay.status_code == 403
    assert replay.json()["detail"]["code"] == "approval_reused"

    other = {**payload, "amount": "150.00", "idempotency_key": "e2e-fallback-key-2"}
    reused = http.post("/withdrawals/alternative", json=other, headers=headers)
    assert reused.status_code == 403
    # P2-004: bound to another operation has its own code (not authorization_failed).
    assert reused.json()["detail"]["code"] == "approval_mismatch"
