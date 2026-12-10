"""Real PostgreSQL row-lock test; skipped unless TEST_DATABASE_URL is supplied."""

import os
import secrets
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone
from decimal import Decimal
from threading import Barrier

import pytest
from sqlalchemy import create_engine, text
from sqlalchemy.orm import Session

from backend.app.database.base import Base
from backend.app.models import Account, AtmDevice, AuthChallenge, AuthSession, Client, Transaction
from backend.app.services.withdrawal_service import authorize


@pytest.mark.skipif(not os.getenv("TEST_DATABASE_URL"), reason="PostgreSQL not configured")
def test_concurrent_requests_debit_once():
    url = os.environ["TEST_DATABASE_URL"]
    assert url.startswith("postgresql+psycopg://"), "Require real PostgreSQL, not SQLite"
    admin_engine = create_engine(url)
    schema = "test_atm_" + secrets.token_hex(8)
    with admin_engine.begin() as connection:
        connection.execute(text(f'CREATE SCHEMA "{schema}"'))
    engine = create_engine(url, connect_args={"options": f"-c search_path={schema}"})
    try:
        Base.metadata.create_all(engine)
        with Session(engine, expire_on_commit=False) as db:
            client = Client(
                first_name="Test", last_name="Only", cnie="TEST-PG",
                phone="000", email="fake@example.test",
                consent_at=datetime.now(timezone.utc),
            )
            atm = AtmDevice(name="TEST-ATM-PG")
            db.add_all([client, atm])
            db.flush()
            account = Account(
                client_id=client.id, account_number="DEMO-PG-ONLY",
                balance=Decimal("500.00"), daily_limit=Decimal("500.00"),
            )
            db.add(account)
            db.flush()
            challenge = AuthChallenge(
                nonce=secrets.token_urlsafe(32), client_id=client.id,
                account_id=account.id, atm_id=atm.id,
                amount=Decimal("100.00"),
                expires_at=datetime.now(timezone.utc) + timedelta(minutes=2),
                status="verified",
            )
            db.add(challenge)
            db.flush()
            session = AuthSession(
                challenge_id=challenge.id, client_id=client.id,
                account_id=account.id, atm_id=atm.id, amount=challenge.amount,
                expires_at=datetime.now(timezone.utc) + timedelta(minutes=2),
            )
            db.add(session)
            db.commit()
            client_id, account_id, challenge_id, session_id, atm_id = (
                client.id, account.id, challenge.id, session.id, atm.id,
            )

        start = Barrier(2)

        def withdraw():
            with Session(engine) as db:
                start.wait(timeout=10)
                return authorize(
                    db, atm_id, session_id, challenge_id, client_id, account_id,
                    Decimal("100.00"), "pg-retry-key",
                ).id

        with ThreadPoolExecutor(max_workers=2) as pool:
            futures = [pool.submit(withdraw) for _ in range(2)]
            assert futures[0].result(timeout=15) == futures[1].result(timeout=15)

        with Session(engine) as db:
            assert db.get(Account, account_id).balance == Decimal("400.00")
            assert db.query(Transaction).count() == 1
    finally:
        engine.dispose()
        with admin_engine.begin() as connection:
            connection.execute(text(f'DROP SCHEMA "{schema}" CASCADE'))
        admin_engine.dispose()


@pytest.mark.skipif(not os.getenv("TEST_DATABASE_URL"), reason="PostgreSQL not configured")
def test_concurrent_refusals_and_withdrawal_keep_audit_chain_valid():
    """E2-6: refusals are audited after rollback without breaking the HMAC chain."""
    from fastapi import HTTPException

    from backend.app.models import AuditEvent
    from backend.app.services.audit_service import verify_stored_chain

    url = os.environ["TEST_DATABASE_URL"]
    assert url.startswith("postgresql+psycopg://"), "Require real PostgreSQL, not SQLite"
    admin_engine = create_engine(url)
    schema = "test_atm_" + secrets.token_hex(8)
    with admin_engine.begin() as connection:
        connection.execute(text(f'CREATE SCHEMA "{schema}"'))
    engine = create_engine(url, connect_args={"options": f"-c search_path={schema}"})
    workers = 4
    try:
        Base.metadata.create_all(engine)
        with Session(engine, expire_on_commit=False) as db:
            client = Client(
                first_name="Test", last_name="Only", cnie="TEST-PG-AUDIT",
                phone="000", email="fake@example.test",
                consent_at=datetime.now(timezone.utc),
            )
            atm = AtmDevice(name="TEST-ATM-PG-AUDIT")
            db.add_all([client, atm])
            db.flush()
            # Room for exactly one 100.00 withdrawal: the others are refused.
            account = Account(
                client_id=client.id, account_number="DEMO-PG-AUDIT",
                balance=Decimal("100.00"), daily_limit=Decimal("500.00"),
            )
            db.add(account)
            db.flush()
            requests = []
            for index in range(workers):
                challenge = AuthChallenge(
                    nonce=secrets.token_urlsafe(32), client_id=client.id,
                    account_id=account.id, atm_id=atm.id, amount=Decimal("100.00"),
                    expires_at=datetime.now(timezone.utc) + timedelta(minutes=2),
                    status="verified",
                )
                db.add(challenge)
                db.flush()
                session = AuthSession(
                    challenge_id=challenge.id, client_id=client.id,
                    account_id=account.id, atm_id=atm.id, amount=challenge.amount,
                    expires_at=datetime.now(timezone.utc) + timedelta(minutes=2),
                )
                db.add(session)
                db.flush()
                requests.append((session.id, challenge.id, f"pg-audit-key-{index}"))
            db.commit()
            client_id, account_id, atm_id = client.id, account.id, atm.id

        start = Barrier(workers)

        def withdraw(request):
            session_id, challenge_id, key = request
            with Session(engine) as db:
                start.wait(timeout=10)
                try:
                    authorize(
                        db, atm_id, session_id, challenge_id, client_id, account_id,
                        Decimal("100.00"), key,
                    )
                    return "accepted"
                except HTTPException as exc:
                    return exc.detail

        with ThreadPoolExecutor(max_workers=workers) as pool:
            outcomes = list(pool.map(withdraw, requests, timeout=30))

        assert outcomes.count("accepted") == 1
        assert outcomes.count("Insufficient balance") == workers - 1
        with Session(engine) as db:
            assert db.get(Account, account_id).balance == Decimal("0.00")
            events = db.query(AuditEvent).order_by(AuditEvent.sequence).all()
            refused = [e for e in events if e.event_type == "withdrawal_refused"]
            assert len(refused) == workers - 1
            assert all(e.detail.startswith("withdrawal:insufficient_balance:") for e in refused)
            assert [e.sequence for e in events] == list(range(1, len(events) + 1))
            chain = verify_stored_chain(db)
            assert chain["valid"] is True and chain["checked"] == len(events)
    finally:
        engine.dispose()
        with admin_engine.begin() as connection:
            connection.execute(text(f'DROP SCHEMA "{schema}" CASCADE'))
        admin_engine.dispose()
