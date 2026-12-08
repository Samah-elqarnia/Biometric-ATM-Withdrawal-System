from datetime import datetime
from decimal import Decimal

from pydantic import BaseModel, ConfigDict, Field


class LoginIn(BaseModel):
    username: str = Field(min_length=1, max_length=100)
    password: str = Field(min_length=1, max_length=256)


class TokenOut(BaseModel):
    access_token: str
    token_type: str = "bearer"
    role: str = Field(description="Staff role: agent, supervisor, auditor or admin")
    expires_in: int


class TotpVerifyIn(BaseModel):
    session_id: str = Field(min_length=1, max_length=36)
    code: str = Field(min_length=6, max_length=8)


class TotpVerifyOut(BaseModel):
    session_id: str
    verified: bool


class ApprovalIn(BaseModel):
    client_id: str
    account_id: str
    amount: Decimal = Field(gt=0, max_digits=14, decimal_places=2)
    idempotency_key: str = Field(min_length=8, max_length=100)
    cnie_checked: bool


class ApprovalOut(BaseModel):
    approval_token: str
    operation_digest: str
    expires_in: int


class AuditEventOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: str
    sequence: int
    event_type: str
    actor_id: str | None
    subject_id: str | None
    detail: str
    created_at: datetime
    hmac: str | None
