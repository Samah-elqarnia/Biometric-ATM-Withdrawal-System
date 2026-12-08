from datetime import datetime
from decimal import Decimal

from pydantic import BaseModel, ConfigDict, field_serializer


def format_amount(value: Decimal | None) -> str | None:
    """Money is always sent as a string with exactly 2 decimals ("500.00")."""
    return None if value is None else f"{value.quantize(Decimal('0.01')):.2f}"


class ClientOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: str
    first_name: str
    last_name: str
    cnie: str
    phone: str
    email: str
    status: str
    consent_at: datetime
    created_at: datetime
    # Ids the portal needs for suspend/reactivate, approval/alternative and
    # template update/revoke. Only the template id and status are exposed:
    # never template bytes, nonces or the subject_id pseudonym. None when the
    # client has no account or no template.
    account_id: str | None = None
    account_number: str | None = None
    account_status: str | None = None
    balance: Decimal | None = None
    daily_limit: Decimal | None = None
    template_id: str | None = None
    template_status: str | None = None

    @field_serializer("balance", "daily_limit")
    def _amounts(self, value: Decimal | None) -> str | None:
        return format_amount(value)


class TransactionOut(BaseModel):
    """One entry of a client's authorised history (no challenge or idempotency key)."""

    model_config = ConfigDict(from_attributes=True)

    id: str
    amount: Decimal
    type: str
    status: str
    atm_id: str | None
    created_at: datetime

    @field_serializer("amount")
    def _amount(self, value: Decimal) -> str:
        return format_amount(value)
