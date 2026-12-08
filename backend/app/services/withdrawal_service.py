import logging
import secrets
from datetime import datetime, timedelta, timezone
from decimal import Decimal

from fastapi import HTTPException
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from backend.app.config import (
    CHALLENGE_TTL_SECONDS, MAX_ATTEMPTS, SESSION_TTL_SECONDS, TOTP_THRESHOLD,
)
from backend.app.errors import normalize_detail
from backend.app.models import (
    Account, AtmDevice, AuthChallenge, AuthSession,
    BiometricTemplate, Client, SubjectLink, Transaction,
)
from backend.app.services.account_service import check_funds_and_limits, require_active
from backend.app.services.audit_service import record
from backend.app.services.biometric_service import verify
from backend.app.services.template_cipher import TemplateCipher

logger = logging.getLogger(__name__)


def _valid_until(value: datetime) -> bool:
    # SQLite may return naive datetimes; PostgreSQL returns timezone-aware ones.
    if value.tzinfo is None:
        value = value.replace(tzinfo=timezone.utc)
    return value > datetime.now(timezone.utc)


def record_refusal(
    db: Session, exc: HTTPException, *, kind: str, account_id: str,
    reference: str, actor_id: str | None,
) -> None:
    """Audit a refused withdrawal (E2-6) in its own committed transaction.

    The refused operation is rolled back first (no debit, no consumed
    challenge), then one ``withdrawal_refused`` event is appended through
    ``record`` (same HMAC chain, same PostgreSQL append lock) and committed.
    Only the account row's owner (server side) is the subject; the detail is
    ``<kind>:<reason code>:<challenge id or idempotency key>``, never an
    amount, a score or a pseudonym.

    If the audit write itself fails (missing key, database error...), it is
    rolled back and logged server-side, and the caller re-raises the ORIGINAL
    refusal: the client always gets the real reason, never an audit error.
    """
    db.rollback()
    code = normalize_detail(exc.status_code, exc.detail)["code"]
    try:
        client_id = db.scalar(select(Account.client_id).where(Account.id == account_id))
        record(
            db, "withdrawal_refused", actor_id=actor_id, subject_id=client_id,
            detail=f"{kind}:{code}:{reference[:100]}",
        )
        db.commit()
    except Exception:
        db.rollback()
        logger.exception("Could not audit a refused %s (%s)", kind, code)


def _challenge(db: Session, challenge_id: str) -> AuthChallenge:
    challenge = db.scalar(
        select(AuthChallenge).where(AuthChallenge.id == challenge_id).with_for_update()
    )
    if challenge is None:
        raise HTTPException(404, "Challenge not found")
    return challenge


def create_challenge(
    db: Session, atm_id: str, identifier: str, amount: Decimal,
) -> AuthChallenge:
    atm = db.get(AtmDevice, atm_id)
    if not atm or atm.status != "active":
        raise HTTPException(403, "ATM is not active")
    client = db.scalar(
        select(Client).where(
            (Client.id == identifier) | (Client.cnie == identifier.strip().upper())
        )
    )
    if not client or client.status != "active":
        raise HTTPException(404, "Active client not found")
    account = db.scalar(select(Account).where(Account.client_id == client.id))
    if not account:
        raise HTTPException(404, "Account not found")
    require_active(db, client.id, account.id)
    # Funds and limits are checked again under a lock at debit time.
    if amount <= 0:
        raise HTTPException(422, "Amount must be positive")
    challenge = AuthChallenge(
        nonce=secrets.token_urlsafe(32), client_id=client.id, account_id=account.id,
        atm_id=atm_id, amount=amount,
        expires_at=datetime.now(timezone.utc) + timedelta(seconds=CHALLENGE_TTL_SECONDS),
    )
    db.add(challenge)
    db.flush()
    record(
        db, "challenge_issued", subject_id=client.id,
        detail=f"{challenge.id}:{amount:.2f}",
    )
    db.commit()
    return challenge


def verify_challenge(
    db: Session, challenge_id: str, client_id: str, atm_id: str,
    face: bytes, fingerprint: bytes, cipher: TemplateCipher,
) -> tuple[str, str, bool]:
    challenge = _challenge(db, challenge_id)
    if challenge.client_id != client_id or challenge.atm_id != atm_id:
        raise HTTPException(403, "Challenge binding mismatch")
    if challenge.status != "issued" or not _valid_until(challenge.expires_at):
        raise HTTPException(409, "Challenge expired or already used")
    require_active(db, client_id, challenge.account_id)
    link = db.scalar(select(SubjectLink).where(SubjectLink.client_id == client_id))
    template = (
        db.scalar(select(BiometricTemplate).where(BiometricTemplate.subject_id == link.subject_id))
        if link else None
    )
    if not template or template.status != "active":
        raise HTTPException(403, "No active biometric template")
    challenge.attempts += 1
    # Image errors count towards the three-attempt limit, too.
    try:
        accepted = verify(face, fingerprint, template, cipher)
    except HTTPException:
        if challenge.attempts >= MAX_ATTEMPTS:
            challenge.status = "blocked"
            record(
                db, "challenge_blocked", subject_id=client_id,
                detail=challenge.id,
            )
        db.commit()
        raise
    if not accepted:
        if challenge.attempts >= MAX_ATTEMPTS:
            challenge.status = "blocked"
        record(
            db, "verification_rejected", subject_id=client_id,
            detail=challenge.id,
        )
        db.commit()
        return "", "rejected", False
    challenge.status = "verified"
    totp_required = challenge.amount >= TOTP_THRESHOLD
    session = AuthSession(
        challenge_id=challenge.id, client_id=client_id, account_id=challenge.account_id,
        atm_id=atm_id, amount=challenge.amount, totp_required=totp_required,
        expires_at=datetime.now(timezone.utc) + timedelta(seconds=SESSION_TTL_SECONDS),
    )
    db.add(session)
    db.flush()
    record(
        db, "verification_accepted", subject_id=client_id,
        detail=session.id,
    )
    db.commit()
    return session.id, "accepted", totp_required


def debit(
    db: Session, account: Account, amount: Decimal, key: str,
    *, atm_id: str | None, challenge_id: str | None, kind: str,
) -> Transaction:
    # Callers MUST lock the account row before calling this function.
    check_funds_and_limits(db, account, amount)
    account.balance -= amount
    transaction = Transaction(
        account_id=account.id, atm_id=atm_id, challenge_id=challenge_id,
        amount=amount, idempotency_key=key, type=kind,
        created_at=datetime.now(timezone.utc),
    )
    db.add(transaction)
    db.flush()
    record(
        db, f"withdrawal_{kind}", subject_id=account.client_id,
        detail=transaction.id,  # never images, biometric scores or secrets
    )
    return transaction


def authorize(
    db: Session, atm_id: str, session_id: str, challenge_id: str,
    client_id: str, account_id: str, amount: Decimal, key: str,
) -> Transaction:
    try:
        return _authorize(
            db, atm_id, session_id, challenge_id, client_id, account_id, amount, key,
        )
    except HTTPException as exc:
        record_refusal(
            db, exc, kind="withdrawal", account_id=account_id,
            reference=challenge_id, actor_id=atm_id,
        )
        raise


def _authorize(
    db: Session, atm_id: str, session_id: str, challenge_id: str,
    client_id: str, account_id: str, amount: Decimal, key: str,
) -> Transaction:
    # PostgreSQL row lock serializes competing debits and idempotency checks.
    account = db.scalar(select(Account).where(Account.id == account_id).with_for_update())
    if not account:
        raise HTTPException(404, "Account not found")
    existing = db.scalar(select(Transaction).where(Transaction.idempotency_key == key))
    if existing:
        existing_session = db.scalar(
            select(AuthSession).where(AuthSession.challenge_id == existing.challenge_id)
        )
        if (existing.type == "withdrawal" and existing.atm_id == atm_id
            and existing.challenge_id == challenge_id and existing.account_id == account_id
            and existing.amount == amount and account.client_id == client_id
            and existing_session is not None and existing_session.id == session_id):
            return existing
        raise HTTPException(409, "Idempotency key reused for a different withdrawal")
    require_active(db, client_id, account_id)
    challenge = _challenge(db, challenge_id)
    session = db.scalar(
        select(AuthSession).where(AuthSession.id == session_id).with_for_update()
    )
    if not session or (
        session.challenge_id != challenge_id or session.client_id != client_id
        or session.account_id != account_id or session.atm_id != atm_id
        or session.amount != amount or challenge.client_id != client_id
        or challenge.account_id != account_id or challenge.atm_id != atm_id
        or challenge.amount != amount
    ):
        raise HTTPException(403, "Transaction binding mismatch")
    if challenge.status != "verified" or session.status != "verified":
        raise HTTPException(409, "Challenge or session already used")
    if not _valid_until(challenge.expires_at) or not _valid_until(session.expires_at):
        raise HTTPException(409, "Challenge or session expired")
    if session.totp_required and not session.totp_verified:
        # A biometric acceptance created this session; TOTP must confirm the
        # same session before money moves. It never replaces a refused biometric.
        raise HTTPException(
            403, {"code": "totp_required", "message": "Second-factor verification required"}
        )
    transaction = debit(
        db, account, amount, key, atm_id=atm_id,
        challenge_id=challenge.id, kind="withdrawal",
    )
    challenge.status = "consumed"
    session.status = "consumed"
    try:
        db.commit()
    except IntegrityError as exc:
        db.rollback()
        raise HTTPException(409, "Transaction already executed") from exc
    return transaction
