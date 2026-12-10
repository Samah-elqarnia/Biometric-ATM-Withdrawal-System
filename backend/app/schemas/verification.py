from datetime import datetime
from decimal import Decimal

from pydantic import BaseModel, Field, field_serializer

from backend.app.schemas.client import format_amount, utc_timestamp


class ChallengeIn(BaseModel):
    identifier: str = Field(min_length=1, max_length=36)
    amount: Decimal = Field(gt=0, max_digits=14, decimal_places=2)


class ChallengeOut(BaseModel):
    challenge_id: str
    nonce: str
    client_id: str
    account_id: str
    amount: Decimal
    expires_at: datetime

    @field_serializer("amount")
    def _amount(self, value: Decimal) -> str:
        return format_amount(value)  # always "1000.00" (E2-11)

    @field_serializer("expires_at")
    def _dates(self, value: datetime) -> str:
        return utc_timestamp(value)


class VerificationOut(BaseModel):
    verification_id: str | None
    decision: str
    totp_required: bool
