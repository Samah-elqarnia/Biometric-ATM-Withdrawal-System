import logging
import math
import secrets
from datetime import datetime, timedelta, timezone
from decimal import Decimal

from fastapi import HTTPException
from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from backend.app.config import (
    MAX_ATTEMPTS, SESSION_TTL_SECONDS, TOTP_THRESHOLD, challenge_ttl_seconds,
    client_failed_window_seconds, client_max_failed_verifications,
)
from backend.app.errors import normalize_detail
from backend.app.models import (
    Account, AtmDevice, AuditEvent, AuthChallenge, AuthSession,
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


FALLBACK_MESSAGE = "Too many failed attempts: please visit a branch"


def _aware(value: datetime) -> datetime:
    return value.replace(tzinfo=timezone.utc) if value.tzinfo is None else value


def _recent_failures(client: Client, now: datetime) -> int:
    """Failures since the last success, while the last one is under the window."""
    if not client.failed_verifications or client.last_failed_at is None:
        return 0
    age = (now - _aware(client.last_failed_at)).total_seconds()
    return client.failed_verifications if age < client_failed_window_seconds() else 0


def _fallback_retry_after(client: Client, now: datetime) -> int | None:
    """Seconds until the client may retry at an ATM, or None if not blocked (E2-3)."""
    if _recent_failures(client, now) < client_max_failed_verifications():
        return None
    unblock = _aware(client.last_failed_at) + timedelta(seconds=client_failed_window_seconds())
    return max(1, math.ceil((unblock - now).total_seconds()))


#: Capture problems the client can cause: they count as biometric failures.
#: Server-side errors (TEMPLATE_INTEGRITY, SECRET_INTEGRITY, MODEL_ERROR,
#: INVALID_TEMPLATE, security errors, any 5xx) never count against the client.
CLIENT_CAPTURE_ERRORS = frozenset({
    "INVALID_IMAGE", "LOW_IMAGE_QUALITY", "FACE_NOT_DETECTED", "MULTIPLE_FACES",
    "FINGERPRINT_UNREADABLE",
})


def _check_failure_settings() -> None:
    """Refuse (500 server_misconfigured) if the per-client limit settings are invalid."""
    try:
        client_max_failed_verifications()
        client_failed_window_seconds()
    except ValueError as exc:
        # The variable name goes to the server log only (never the value, never
        # the response: G9 retouch).
        logger.error("Biometric attempt limit refused: invalid CLIENT_* setting (%s)", exc)
        raise HTTPException(500, {
            "code": "server_misconfigured", "message": "Server misconfiguration",
        }) from exc


def _challenge_ttl() -> int:
    """Configured challenge lifetime; invalid setting -> 500 server_misconfigured (P2-009)."""
    try:
        return challenge_ttl_seconds()
    except ValueError as exc:
        logger.error("Challenge refused: invalid CHALLENGE_TTL_SECONDS setting (%s)", exc)
        raise HTTPException(500, {
            "code": "server_misconfigured", "message": "Server misconfiguration",
        }) from exc


def _counts_against_client(exc: HTTPException) -> bool:
    if exc.status_code >= 500:
        return False
    return normalize_detail(exc.status_code, exc.detail)["code"] in CLIENT_CAPTURE_ERRORS


def _fallback_required(retry_after: int) -> HTTPException:
    # Neutral message, no count, no score: the ATM directs the client to a branch.
    return HTTPException(
        429, {"code": "fallback_required", "message": FALLBACK_MESSAGE},
        headers={"Retry-After": str(retry_after)},
    )


#: Consecutive wrong TOTP codes on one verification session before it is locked (R-105).
TOTP_MAX_FAILURES = 3


def blocked_session_error(db: Session, session: AuthSession) -> HTTPException:
    """The 429 ``fallback_required`` answer for a session locked by TOTP failures."""
    client = db.get(Client, session.client_id)
    now = datetime.now(timezone.utc)
    retry_after = _fallback_retry_after(client, now) if client else None
    return _fallback_required(retry_after or client_failed_window_seconds())


def register_totp_failure(db: Session, session: AuthSession) -> HTTPException | None:
    """After a recorded ``totp_failed``: lock the session on the third failure.

    The failures of a session are the ``totp_failed`` audit events carrying its id
    (persistent, no new column). The lock marks the session ``blocked`` and puts the
    client in the same branch-fallback state as three biometric refusals, for the
    same configured window, so the ATM shows the same ``fallback_required`` answer.
    Returns that 429 to raise, or None while the session is not locked. Commits when
    it locks; the caller commits otherwise.
    """
    failures = db.scalar(
        select(func.count()).select_from(AuditEvent).where(
            AuditEvent.event_type == "totp_failed", AuditEvent.detail == session.id,
        )
    )
    if failures < TOTP_MAX_FAILURES:
        return None
    session.status = "blocked"
    client = db.scalar(select(Client).where(Client.id == session.client_id).with_for_update())
    now = datetime.now(timezone.utc)
    client.failed_verifications = max(
        client.failed_verifications or 0, client_max_failed_verifications(),
    )
    client.last_failed_at = now
    record(db, "totp_session_locked", subject_id=client.id, detail=session.id)
    db.commit()
    return blocked_session_error(db, session)


def _register_failure(
    db: Session, client: Client, challenge: AuthChallenge, *, count_client: bool = True,
) -> None:
    """Count one failure for the challenge and, if ``count_client``, for the
    client (row locked by the caller)."""
    failures = 0
    if count_client:
        now = datetime.now(timezone.utc)
        failures = _recent_failures(client, now) + 1
        client.failed_verifications = failures
        client.last_failed_at = now
    client_blocked = failures >= client_max_failed_verifications()
    if challenge.attempts >= MAX_ATTEMPTS or client_blocked:
        challenge.status = "blocked"
        record(db, "challenge_blocked", subject_id=client.id, detail=challenge.id)
    if failures == client_max_failed_verifications():
        record(db, "client_blocked", subject_id=client.id, detail=challenge.id)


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
    _check_failure_settings()
    retry_after = _fallback_retry_after(client, datetime.now(timezone.utc))
    if retry_after is not None:
        record(
            db, "challenge_refused_fallback_required", actor_id=atm_id,
            subject_id=client.id,
        )
        db.commit()
        raise _fallback_required(retry_after)
    if amount <= 0:
        raise HTTPException(422, "Amount must be positive")
    # E2-10: an amount above the balance or the daily limit is refused BEFORE
    # any biometric or TOTP step. The authoritative check stays in debit(),
    # under the account row lock, because another debit may happen meanwhile.
    check_funds_and_limits(db, account, amount)
    challenge = AuthChallenge(
        nonce=secrets.token_urlsafe(32), client_id=client.id, account_id=account.id,
        atm_id=atm_id, amount=amount,
        expires_at=datetime.now(timezone.utc) + timedelta(seconds=_challenge_ttl()),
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
    _check_failure_settings()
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
    # Per-client limit (E2-3): the client row is locked so concurrent
    # verifications on several challenges cannot exceed the limit.
    client = db.scalar(select(Client).where(Client.id == client_id).with_for_update())
    retry_after = _fallback_retry_after(client, datetime.now(timezone.utc))
    if retry_after is not None:
        challenge.status = "blocked"
        record(
            db, "verification_refused_fallback_required", subject_id=client_id,
            detail=challenge.id,
        )
        db.commit()
        raise _fallback_required(retry_after)
    challenge.attempts += 1
    # Image errors count towards the three-attempt limits, too.
    try:
        accepted = verify(face, fingerprint, template, cipher)
    except HTTPException as exc:
        _register_failure(db, client, challenge, count_client=_counts_against_client(exc))
        db.commit()
        raise
    if not accepted:
        record(
            db, "verification_rejected", subject_id=client_id,
            detail=challenge.id,
        )
        _register_failure(db, client, challenge)
        db.commit()
        return "", "rejected", False
    client.failed_verifications = 0
    client.last_failed_at = None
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


#: Stable audit name of an executed withdrawal, per transaction type. Before G9
#: the ATM withdrawal was journaled as ``withdrawal_withdrawal`` (built from the
#: type); events already in a database keep that name (append-only journal).
EXECUTED_EVENTS = {
    "withdrawal": "withdrawal_executed",
    "alternative": "withdrawal_alternative",
}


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
        db, EXECUTED_EVENTS[kind], subject_id=account.client_id,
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
