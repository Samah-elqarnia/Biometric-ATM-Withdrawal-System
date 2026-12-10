from datetime import datetime, timedelta, timezone
from decimal import Decimal

from fastapi import HTTPException
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from backend.app.models import Account, Transaction, UsedApproval
from backend.app.services.account_service import require_active
from backend.app.services.audit_service import record
from backend.app.services.withdrawal_service import debit, record_refusal
from security.config import approval_token_ttl_seconds
from security.transaction_security.transaction_integrity import operation_digest


def operation_digest_for(
    client_id: str,
    account_id: str,
    amount: Decimal | str,
    idempotency_key: str,
    cnie_checked: bool,
) -> str:
    """Digest the supervisor signs; recomputed by the route from the request."""
    return operation_digest("alternative", {
        "client_id": client_id,
        "account_id": account_id,
        "amount": amount,
        "idempotency_key": idempotency_key,
        "cnie_checked": cnie_checked,
    })


def alternative(
    db: Session, client_id: str, account_id: str, amount: Decimal,
    idempotency_key: str, agent_id: str, supervisor_id: str,
    cnie_checked: bool, *, motif: str | None = None, approval_jti: str = "",
    approval_expires_at: datetime | None = None,
) -> Transaction:
    try:
        return _alternative(
            db, client_id, account_id, amount, idempotency_key,
            agent_id, supervisor_id, cnie_checked, motif=motif,
            approval_jti=approval_jti, approval_expires_at=approval_expires_at,
        )
    except HTTPException as exc:
        # Same audit as ATM refusals, marked "alternative" in the detail.
        record_refusal(
            db, exc, kind="alternative", account_id=account_id,
            reference=idempotency_key, actor_id=agent_id,
        )
        raise


def _alternative(
    db: Session, client_id: str, account_id: str, amount: Decimal,
    idempotency_key: str, agent_id: str, supervisor_id: str,
    cnie_checked: bool, *, motif: str | None = None, approval_jti: str = "",
    approval_expires_at: datetime | None = None,
) -> Transaction:
    # agent_id and supervisor_id MUST come from authenticated dependencies,
    # never from request-supplied role/approval strings.
    if not cnie_checked or agent_id == supervisor_id:
        raise HTTPException(403, "CNIE check and distinct supervisor approval required")
    # E3-6: an approval token is single use. The use is committed before the
    # debit, so a second presentation is refused even if the first attempt was
    # then refused; a retry asks the supervisor for a new approval.
    if approval_jti:
        db.add(UsedApproval(
            jti=approval_jti,
            expires_at=approval_expires_at or (
                datetime.now(timezone.utc)
                + timedelta(seconds=approval_token_ttl_seconds())
            ),
        ))
        try:
            db.commit()
        except IntegrityError as exc:
            db.rollback()
            raise HTTPException(
                403,
                {"code": "approval_reused", "message": "Supervisor approval was already used"},
            ) from exc
    account = db.scalar(select(Account).where(Account.id == account_id).with_for_update())
    if not account:
        raise HTTPException(404, "Account not found")
    existing = db.scalar(select(Transaction).where(Transaction.idempotency_key == idempotency_key))
    if existing:
        if (
            existing.type == "alternative" and existing.account_id == account_id
            and existing.amount == amount and account.client_id == client_id
        ):
            return existing
        raise HTTPException(409, "Idempotency key reused")
    require_active(db, client_id, account_id)
    # P2-003: the free-text reason is journaled with the operation, never as a
    # personal field (no name, no CNIE); control characters are flattened.
    comment = " ".join((motif or "").split())[:100]
    record(
        db, "supervisor_approval_used", actor_id=supervisor_id, subject_id=client_id,
        detail=f"{idempotency_key}:{comment}" if comment else idempotency_key,
    )
    transaction = debit(
        db, account, amount, idempotency_key,
        atm_id=None, challenge_id=None, kind="alternative",
    )
    try:
        db.commit()
    except IntegrityError as exc:
        db.rollback()
        raise HTTPException(409, "Transaction already executed") from exc
    return transaction
