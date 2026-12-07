from datetime import datetime, time, timedelta, timezone
from decimal import Decimal

from fastapi import HTTPException
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from backend.app.models import Account, Client, Transaction


def require_active(db: Session, client_id: str, account_id: str) -> Account:
    client = db.get(Client, client_id)
    account = db.get(Account, account_id)
    if not client or client.status != "active" or not account or (
        account.client_id != client_id or account.status != "active"
    ):
        raise HTTPException(403, "Client or account is not active")
    return account


def check_funds_and_limits(db: Session, account: Account, amount: Decimal) -> None:
    if amount <= 0 or amount != amount.quantize(Decimal("0.01")):
        raise HTTPException(422, "Amount must be positive with at most two decimals")
    if account.balance < amount:
        raise HTTPException(409, "Insufficient balance")
    start = datetime.combine(datetime.now(timezone.utc).date(), time.min, tzinfo=timezone.utc)
    spent = db.scalar(
        select(func.sum(Transaction.amount)).where(
            Transaction.account_id == account.id,
            Transaction.status == "accepted",
            Transaction.created_at >= start,
            Transaction.created_at < start + timedelta(days=1),
        )
    ) or Decimal("0")
    if spent + amount > account.daily_limit:
        raise HTTPException(409, "Daily limit exceeded")
