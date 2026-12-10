from decimal import Decimal
from uuid import uuid4

from sqlalchemy import CheckConstraint, ForeignKey, Numeric, String
from sqlalchemy.orm import Mapped, mapped_column

from backend.app.database.base import Base


class Account(Base):
    __tablename__ = "accounts"
    # E2-14: a balance can never go below zero in the database either, not only
    # in the service layer. The 36-character string ids are kept on purpose:
    # they are portable and let the SQLite unit tests and PostgreSQL share one
    # model (see docs; a UUID type would be PostgreSQL-only).
    __table_args__ = (
        CheckConstraint("balance >= 0", name="ck_accounts_balance_non_negative"),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=lambda: str(uuid4()))
    client_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("clients.id"), unique=True, index=True
    )
    account_number: Mapped[str] = mapped_column(String(32), unique=True)
    balance: Mapped[Decimal] = mapped_column(Numeric(14, 2))
    daily_limit: Mapped[Decimal] = mapped_column(Numeric(14, 2))
    status: Mapped[str] = mapped_column(String(20), default="active")
