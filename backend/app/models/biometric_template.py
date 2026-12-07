from datetime import datetime, timezone
from uuid import uuid4

from sqlalchemy import DateTime, ForeignKey, LargeBinary, String
from sqlalchemy.orm import Mapped, mapped_column

from backend.app.database.base import Base


class SubjectLink(Base):
    __tablename__ = "subject_links"

    subject_id: Mapped[str] = mapped_column(String(36), primary_key=True)
    client_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("clients.id"), unique=True, index=True
    )


class BiometricTemplate(Base):
    __tablename__ = "biometric_templates"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=lambda: str(uuid4()))
    subject_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("subject_links.subject_id"), unique=True, index=True
    )
    face_template: Mapped[bytes] = mapped_column(LargeBinary)
    fingerprint_template: Mapped[bytes] = mapped_column(LargeBinary)
    # Student 3 populates distinct AES-GCM nonces with a versioned encryption key.
    face_nonce: Mapped[bytes | None] = mapped_column(LargeBinary)
    fingerprint_nonce: Mapped[bytes | None] = mapped_column(LargeBinary)
    key_version: Mapped[str] = mapped_column(String(30), default="test-only")
    model_version: Mapped[str] = mapped_column(String(30))
    status: Mapped[str] = mapped_column(String(20), default="active")
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=lambda: datetime.now(timezone.utc)
    )
