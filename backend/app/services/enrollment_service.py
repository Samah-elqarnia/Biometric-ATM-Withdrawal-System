from datetime import datetime, timezone
from decimal import Decimal
from uuid import uuid4

from fastapi import HTTPException
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from backend.app.models import Account, BiometricTemplate, Client, SubjectLink
from backend.app.services.biometric_service import templates
from backend.app.services.template_cipher import TemplateCipher
from biometrics.config import MODEL_VERSION


def enroll(
    db: Session, first_name: str, last_name: str, cnie: str, phone: str,
    email: str, consent: bool, face: bytes, fingerprint: bytes,
    cipher: TemplateCipher,
) -> Client:
    if not consent:
        raise HTTPException(422, "Explicit consent is required")
    cnie = cnie.strip().upper()
    if not cnie:
        raise HTTPException(422, "CNIE is required")
    if db.scalar(select(Client.id).where(Client.cnie == cnie)):
        raise HTTPException(409, "CNIE already enrolled")
    encrypted_face, encrypted_fingerprint = templates(face, fingerprint, cipher)
    client = Client(
        first_name=first_name, last_name=last_name, cnie=cnie,
        phone=phone, email=email, consent_at=datetime.now(timezone.utc),
    )
    subject_id = str(uuid4())
    db.add(client)
    db.flush()
    db.add(SubjectLink(subject_id=subject_id, client_id=client.id))
    db.flush()
    db.add(BiometricTemplate(
        subject_id=subject_id, face_template=encrypted_face,
        fingerprint_template=encrypted_fingerprint, model_version=MODEL_VERSION,
    ))
    db.add(Account(
        client_id=client.id, account_number=f"DEMO-{uuid4().hex[:16].upper()}",
        balance=Decimal("0.00"), daily_limit=Decimal("2000.00"),
    ))
    try:
        db.commit()
    except IntegrityError as exc:
        db.rollback()
        raise HTTPException(409, "CNIE already enrolled") from exc
    return client
