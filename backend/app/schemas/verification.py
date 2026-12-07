from datetime import datetime
from decimal import Decimal

from pydantic import BaseModel, Field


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


class VerificationOut(BaseModel):
    verification_id: str | None
    decision: str
    totp_required: bool
