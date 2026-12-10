import base64
import json
import os
from decimal import Decimal
from urllib.parse import parse_qs, urlparse

import pytest
from fastapi import Request
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, select
from sqlalchemy.orm import Session
from sqlalchemy.pool import StaticPool

# Import-time engine must never connect to a real PostgreSQL database during tests.
os.environ.setdefault("DATABASE_URL", "sqlite+pysqlite://")
# Deterministic, disposable keys: real crypto runs in tests, nothing is skipped.
_TEST_TEMPLATE_KEY = base64.b64encode(b"t" * 32).decode("ascii")
os.environ.setdefault(
    "JWT_SECRET", "test-jwt-secret-0123456789abcdef0123456789abcdef"
)
os.environ.setdefault(
    "AUDIT_HMAC_KEY", "test-audit-hmac-key-0123456789abcdef0123456789"
)
os.environ.setdefault(
    "SECURITY_HMAC_KEY", "test-security-hmac-key-0123456789abcdef012345"
)
os.environ.setdefault(
    "TEMPLATE_ENCRYPTION_KEYS", json.dumps({"test-v1": _TEST_TEMPLATE_KEY})
)
os.environ.setdefault("TEMPLATE_KEY_VERSION", "test-v1")
# Unit tests use the in-memory nonce/limiter defaults; persistence has its own tests.
os.environ.setdefault("STATE_STORE", "memory")
os.environ.setdefault("LOGIN_MAX_ATTEMPTS", "5")
os.environ.setdefault("LOGIN_WINDOW_SECONDS", "300")

from backend.app.database.base import Base
from backend.app.database.connection import get_db
from backend.app.main import app
from backend.app.models import Account, AtmDevice, BiometricTemplate, SubjectLink
from backend.app.security_boundary import (
    Actor, SupervisorApproval, get_actor, get_atm, get_supervisor_approval,
)
from biometrics.evaluation.experiments import generate_capture
from security.transaction_security.transaction_integrity import (
    operation_digest, sign_digest, transaction_digest,
)

#: Shared secret of the simulated ATM; the real one never reaches the browser.
TEST_ATM_SECRET = "test-atm-secret-0123456789abcdef0123456789abcdef"


@pytest.fixture
def db():
    engine = create_engine(
        "sqlite+pysqlite://", connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    Base.metadata.create_all(engine)
    with Session(engine, expire_on_commit=False) as session:
        yield session
    engine.dispose()


@pytest.fixture
def context(db):
    atm = AtmDevice(name="TEST-ATM")
    db.add(atm)
    db.commit()
    os.environ["ATM_KEYS"] = json.dumps({atm.id: TEST_ATM_SECRET})
    actor = Actor(id="staff-agent", role="agent")
    supervisor = Actor(id="staff-supervisor", role="supervisor")

    def session_override():
        yield db

    async def approval_override(request: Request) -> SupervisorApproval:
        """Trusted simulated supervisor, bound to the operation in the body."""
        raw = await request.body()
        body = json.loads(raw) if raw else {}
        digest = operation_digest("alternative", {
            "client_id": body.get("client_id", ""),
            "account_id": body.get("account_id", ""),
            "amount": Decimal(str(body.get("amount", "0"))),
            "idempotency_key": body.get("idempotency_key", ""),
            "cnie_checked": bool(body.get("cnie_checked", False)),
        })
        return SupervisorApproval(
            id=supervisor.id, role=supervisor.role, operation_digest=digest
        )

    app.dependency_overrides[get_db] = session_override
    app.dependency_overrides[get_actor] = lambda: actor
    app.dependency_overrides[get_atm] = lambda: atm.id
    app.dependency_overrides[get_supervisor_approval] = approval_override
    with TestClient(app) as http:
        yield {
            "http": http, "db": db, "atm": atm, "agent": actor,
            "supervisor": supervisor,
        }
    app.dependency_overrides.clear()


@pytest.fixture
def sign(context):
    """Sign a withdrawal exactly as the ATM would before sending it."""
    atm_id = context["atm"].id

    def _sign(payload):
        digest = transaction_digest(
            kind="withdrawal", client_id=payload.get("client_id", ""),
            account_id=payload.get("account_id", ""), amount=payload.get("amount", ""),
            idempotency_key=payload.get("idempotency_key", ""),
            session_id=payload.get("session_id", ""),
            challenge_id=payload.get("challenge_id", ""), atm_id=atm_id,
        )
        return sign_digest(TEST_ATM_SECRET, digest)

    return _sign


@pytest.fixture
def enrolled(context):
    http, db = context["http"], context["db"]
    face = generate_capture(101, 1000, "face")
    fingerprint = generate_capture(101, 1000, "fingerprint")
    response = http.post("/enroll", data={
        "first_name": "Demo", "last_name": "Only", "cnie": "TEST-101",
        "phone": "000000000", "email": "fake@example.test", "consent": "true",
    }, files={
        "face_image": ("face.png", face, "image/png"),
        "fingerprint_image": ("fingerprint.png", fingerprint, "image/png"),
    })
    assert response.status_code == 201, response.text
    body = response.json()
    client_id = body["client_id"]
    totp_secret = parse_qs(urlparse(body["totp_uri"]).query)["secret"][0]
    account = db.scalar(select(Account).where(Account.client_id == client_id))
    account.balance = Decimal("1500.00")
    account.daily_limit = Decimal("700.00")
    db.commit()
    link = db.scalar(select(SubjectLink).where(SubjectLink.client_id == client_id))
    template = db.scalar(select(BiometricTemplate).where(
        BiometricTemplate.subject_id == link.subject_id
    ))
    return {
        "id": client_id, "account": account, "template": template,
        "face": face, "fingerprint": fingerprint,
        "totp_secret": totp_secret, "totp_uri": body["totp_uri"],
    }
