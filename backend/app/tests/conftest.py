import os
from decimal import Decimal

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, select
from sqlalchemy.orm import Session
from sqlalchemy.pool import StaticPool

# Import-time engine must never connect to a real PostgreSQL database during tests.
os.environ.setdefault("DATABASE_URL", "sqlite+pysqlite://")
os.environ["ALLOW_INSECURE_TEST_CIPHER"] = "1"

from backend.app.database.base import Base
from backend.app.database.connection import get_db
from backend.app.main import app
from backend.app.models import Account, AtmDevice, BiometricTemplate, SubjectLink
from backend.app.security_boundary import Actor, get_actor, get_atm, get_supervisor_approval
from biometrics.evaluation.experiments import generate_capture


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
    actor = Actor(id="staff-agent", role="agent")
    supervisor = Actor(id="staff-supervisor", role="supervisor")

    def session_override():
        yield db

    app.dependency_overrides[get_db] = session_override
    app.dependency_overrides[get_actor] = lambda: actor
    app.dependency_overrides[get_atm] = lambda: atm.id
    app.dependency_overrides[get_supervisor_approval] = lambda: supervisor
    with TestClient(app) as http:
        yield {
            "http": http, "db": db, "atm": atm, "agent": actor,
            "supervisor": supervisor,
        }
    app.dependency_overrides.clear()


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
    client_id = response.json()["client_id"]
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
    }
