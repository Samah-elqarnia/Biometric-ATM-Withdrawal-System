from datetime import datetime, timezone
from uuid import uuid4

from sqlalchemy import DateTime, Integer, String, text
from sqlalchemy.orm import Mapped, mapped_column

from backend.app.database.base import Base


class Client(Base):
    __tablename__ = "clients"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=lambda: str(uuid4()))
    first_name: Mapped[str] = mapped_column(String(100))
    last_name: Mapped[str] = mapped_column(String(100))
    cnie: Mapped[str] = mapped_column(String(30), unique=True, index=True)
    phone: Mapped[str] = mapped_column(String(30))
    email: Mapped[str] = mapped_column(String(255))
    status: Mapped[str] = mapped_column(String(20), default="active")
    consent_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=lambda: datetime.now(timezone.utc)
    )
    # Per-client biometric failure counter (E2-3, migration 0003): reset on a
    # successful verification or a supervisor reactivation.
    failed_verifications: Mapped[int] = mapped_column(
        Integer, default=0, server_default=text("0")
    )
    last_failed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
