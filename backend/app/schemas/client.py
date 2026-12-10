from datetime import datetime, timezone
from decimal import Decimal

from pydantic import BaseModel, ConfigDict, field_serializer


def format_amount(value: Decimal | None) -> str | None:
    """Money is always sent as a string with exactly 2 decimals ("500.00")."""
    return None if value is None else f"{value.quantize(Decimal('0.01')):.2f}"


def utc_timestamp(value: datetime | None) -> str | None:
    """ISO 8601 in UTC with an explicit ``Z`` suffix (P2-002).

    A naive value coming from SQLite is read as UTC, never as local time.
    """
    if value is None:
        return None
    if value.tzinfo is None:
        value = value.replace(tzinfo=timezone.utc)
    else:
        value = value.astimezone(timezone.utc)
    return value.isoformat().replace("+00:00", "Z")


def mask_tail(value: str, visible: int = 2) -> str:
    """Keep only the last ``visible`` characters, mask the rest."""
    value = value or ""
    if len(value) <= visible:
        return "*" * len(value)
    return "*" * (len(value) - visible) + value[-visible:]


def mask_cnie(value: str) -> str:
    return mask_tail(value, 2)


def mask_phone(value: str) -> str:
    return mask_tail(value, 2)


def mask_email(value: str) -> str:
    """Keep the first letter of the local part and the domain."""
    local, sep, domain = (value or "").partition("@")
    if not sep or not local:
        return mask_tail(value, 2)
    return f"{local[0]}***@{domain}"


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

    @field_serializer("consent_at", "created_at")
    def _dates(self, value: datetime) -> str:
        return utc_timestamp(value)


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

    @field_serializer("created_at")
    def _dates(self, value: datetime) -> str:
        return utc_timestamp(value)
