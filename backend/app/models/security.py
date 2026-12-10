from datetime import datetime, timezone
from decimal import Decimal
from uuid import uuid4

from sqlalchemy import DateTime, Float, ForeignKey, Integer, LargeBinary, Numeric, String
from sqlalchemy.orm import Mapped, mapped_column

from backend.app.database.base import Base


class User(Base):
    __tablename__ = "users"
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=lambda: str(uuid4()))
    username: Mapped[str] = mapped_column(String(100), unique=True)
    password_hash: Mapped[str] = mapped_column(String(255))
    role: Mapped[str] = mapped_column(String(30))
    status: Mapped[str] = mapped_column(String(20), default="active")


class AtmDevice(Base):
    __tablename__ = "atm_devices"
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=lambda: str(uuid4()))
    name: Mapped[str] = mapped_column(String(100), unique=True)
    status: Mapped[str] = mapped_column(String(20), default="active")
    # Authentication/signing certificate is supplied by Student 3, never stored in React.


class AuthChallenge(Base):
    __tablename__ = "auth_challenges"
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=lambda: str(uuid4()))
    nonce: Mapped[str] = mapped_column(String(100), unique=True)
    client_id: Mapped[str] = mapped_column(String(36), ForeignKey("clients.id"))
    account_id: Mapped[str] = mapped_column(String(36), ForeignKey("accounts.id"))
    atm_id: Mapped[str] = mapped_column(String(36), ForeignKey("atm_devices.id"))
    amount: Mapped[Decimal] = mapped_column(Numeric(14, 2))
    status: Mapped[str] = mapped_column(String(20), default="issued")
    attempts: Mapped[int] = mapped_column(Integer, default=0)
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=lambda: datetime.now(timezone.utc)
    )


class AuthSession(Base):
    __tablename__ = "auth_sessions"
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=lambda: str(uuid4()))
    challenge_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("auth_challenges.id"), unique=True
    )
    client_id: Mapped[str] = mapped_column(String(36), ForeignKey("clients.id"))
    account_id: Mapped[str] = mapped_column(String(36), ForeignKey("accounts.id"))
    atm_id: Mapped[str] = mapped_column(String(36), ForeignKey("atm_devices.id"))
    amount: Mapped[Decimal] = mapped_column(Numeric(14, 2))
    status: Mapped[str] = mapped_column(String(20), default="verified")
    totp_required: Mapped[bool] = mapped_column(default=False)
    # Set only by /auth/totp/verify, never by the withdrawal request itself.
    totp_verified: Mapped[bool] = mapped_column(default=False)
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))


class TotpSecret(Base):
    __tablename__ = "totp_secrets"
    client_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("clients.id"), primary_key=True
    )
    ciphertext: Mapped[bytes] = mapped_column(LargeBinary)
    key_version: Mapped[str] = mapped_column(String(30))
    last_used_step: Mapped[int | None] = mapped_column(Integer)


class AuditEvent(Base):
    __tablename__ = "audit_events"
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=lambda: str(uuid4()))
    # Monotonic append order; the HMAC chain is verified in this order.
    sequence: Mapped[int] = mapped_column(Integer, default=0, index=True)
    event_type: Mapped[str] = mapped_column(String(50))
    actor_id: Mapped[str | None] = mapped_column(String(36))
    subject_id: Mapped[str | None] = mapped_column(String(36))
    detail: Mapped[str] = mapped_column(String(250), default="")
    previous_hmac: Mapped[str | None] = mapped_column(String(64))
    hmac: Mapped[str | None] = mapped_column(String(64))
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=lambda: datetime.now(timezone.utc)
    )


class RevokedToken(Base):
    """Staff access tokens revoked by /auth/logout (E3-6), kept until they expire.

    Stored in the database, never in memory: a revocation must survive a
    restart and be seen by every worker process.
    """

    __tablename__ = "revoked_tokens"
    jti: Mapped[str] = mapped_column(String(64), primary_key=True)
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), index=True)
    revoked_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=lambda: datetime.now(timezone.utc)
    )


class UsedApproval(Base):
    """Supervisor approval tokens already presented (E3-6: single use).

    Only the token ``jti`` and its expiry are stored: no digest, no supervisor
    id, so the row says nothing about the operation. The row is written in the
    same transaction as the debit it authorised.
    """

    __tablename__ = "used_approvals"
    jti: Mapped[str] = mapped_column(String(64), primary_key=True)
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), index=True)
    used_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=lambda: datetime.now(timezone.utc)
    )


class UsedNonce(Base):
    """ATM request nonces already consumed (anti-replay), kept until they expire.

    Only a keyed hash of the nonce is stored. ``expires_at`` is a Unix timestamp.
    """

    __tablename__ = "used_nonces"
    scope: Mapped[str] = mapped_column(String(128), primary_key=True)
    nonce_hash: Mapped[str] = mapped_column(String(64), primary_key=True)
    expires_at: Mapped[float] = mapped_column(Float(53), index=True)


class RateLimitCounter(Base):
    """Fixed-window counters of the rate limiters (login, TOTP), keyed by hash.

    ``key_hash`` hides usernames and IPs; ``window_start`` and ``expires_at``
    (= the moment the key is unblocked) are Unix timestamps.
    """

    __tablename__ = "rate_limit_counters"
    key_hash: Mapped[str] = mapped_column(String(64), primary_key=True)
    count: Mapped[int] = mapped_column(Integer, default=0)
    window_start: Mapped[float] = mapped_column(Float(53))
    expires_at: Mapped[float] = mapped_column(Float(53), index=True)
