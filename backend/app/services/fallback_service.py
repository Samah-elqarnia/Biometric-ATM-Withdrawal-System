from decimal import Decimal

from fastapi import HTTPException
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from backend.app.models import Account, Transaction
from backend.app.services.account_service import require_active
from backend.app.services.withdrawal_service import debit


def alternative(
    db: Session, client_id: str, account_id: str, amount: Decimal,
    idempotency_key: str, agent_id: str, supervisor_id: str,
    cnie_checked: bool,
) -> Transaction:
    # agent_id and supervisor_id MUST come from authenticated dependencies,
    # never from request-supplied role/approval strings.
    if not cnie_checked or agent_id == supervisor_id:
        raise HTTPException(403, "CNIE check and distinct supervisor approval required")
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
