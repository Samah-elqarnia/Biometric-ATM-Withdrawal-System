from decimal import Decimal

from pydantic import BaseModel, Field, field_serializer

from backend.app.schemas.client import format_amount


class WithdrawalIn(BaseModel):
    client_id: str
    account_id: str
    amount: Decimal = Field(gt=0, max_digits=14, decimal_places=2)
    challenge_id: str
    session_id: str
    idempotency_key: str = Field(min_length=8, max_length=100)


class AlternativeIn(BaseModel):
    client_id: str
    account_id: str
    amount: Decimal = Field(gt=0, max_digits=14, decimal_places=2)
    idempotency_key: str = Field(min_length=8, max_length=100)
    cnie_checked: bool
    # P2-003: free-text reason, optional and journaled with the operation. It is
    # NOT part of the approval digest: the approval binds the money fields only.
    motif: str | None = Field(None, max_length=200)


class WithdrawalOut(BaseModel):
    transaction_id: str
    status: str
    amount: Decimal

    @field_serializer("amount")
    def _amount(self, value: Decimal) -> str:
        return format_amount(value)  # always "300.00", first call and replay alike (E2-11)
