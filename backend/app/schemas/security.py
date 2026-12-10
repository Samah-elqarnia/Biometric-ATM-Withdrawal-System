from datetime import datetime
from decimal import Decimal
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, field_serializer

from backend.app.schemas.client import utc_timestamp


class LoginIn(BaseModel):
    username: str = Field(min_length=1, max_length=100)
    password: str = Field(min_length=1, max_length=256)


class TokenOut(BaseModel):
    access_token: str
    token_type: str = "bearer"
    role: str = Field(description="Staff role: agent, supervisor, auditor or admin")
    expires_in: int


class LogoutOut(BaseModel):
    status: Literal["logged_out"] = "logged_out"


class MeOut(BaseModel):
    """Who is logged in (E3-6). Never the password hash, the token or its jti."""

    user_id: str
    username: str
    role: str = Field(description="Staff role: agent, supervisor, auditor or admin")
    expires_at: datetime = Field(description="Expiry of the presented token (ISO 8601, UTC)")

    @field_serializer("expires_at")
    def _dates(self, value: datetime) -> str:
        return utc_timestamp(value)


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

    @field_serializer("created_at")
    def _dates(self, value: datetime) -> str:
        return utc_timestamp(value)
