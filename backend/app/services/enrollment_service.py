import logging
from datetime import datetime, timezone
from decimal import Decimal
from uuid import uuid4

from fastapi import HTTPException
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from backend.app.config import demo_initial_balance
from backend.app.models import (
    Account, BiometricTemplate, Client, SubjectLink, TotpSecret,
)
from backend.app.services.audit_service import record
from backend.app.services.biometric_service import templates
from backend.app.services.template_cipher import TemplateCipher, encrypt_client_secret
from biometrics.config import MODEL_VERSION
from security.totp.totp_service import generate_secret, provisioning_uri

logger = logging.getLogger(__name__)


def enroll(
    db: Session, first_name: str, last_name: str, cnie: str, phone: str,
    email: str, consent: bool, face: bytes, fingerprint: bytes,
    cipher: TemplateCipher, *, actor_id: str,
) -> tuple[Client, str]:
    """Create the client, the protected templates and a one-time TOTP secret.

    Returns the client and its ``otpauth://`` provisioning URI, which is shown
    once and never stored in clear text. Its label is ``<issuer>:<client_id>``
    (E3-8): no CNIE, name, phone or email.
    """
    try:
        # Validated first so a misconfiguration never leaves a half-done enrollment.
        opening_balance = demo_initial_balance()
    except ValueError as exc:
        # The rejected value itself is never logged.
        logger.error("Enrollment refused: invalid DEMO_INITIAL_BALANCE setting")
        # Generic message: the variable name stays in the log above (G9 retouch).
        raise HTTPException(500, {
            "code": "server_misconfigured", "message": "Server misconfiguration",
        }) from exc
    if not consent:
        raise HTTPException(422, "Explicit consent is required")
    cnie = cnie.strip().upper()
    if not cnie:
        raise HTTPException(422, "CNIE is required")
    if db.scalar(select(Client.id).where(Client.cnie == cnie)):
        raise HTTPException(409, "CNIE already enrolled")
    subject_id = str(uuid4())
    encrypted = templates(face, fingerprint, cipher, subject_id)
    client = Client(
        first_name=first_name, last_name=last_name, cnie=cnie,
        phone=phone, email=email, consent_at=datetime.now(timezone.utc),
    )
    db.add(client)
    db.flush()
    db.add(SubjectLink(subject_id=subject_id, client_id=client.id))
    db.flush()
    db.add(BiometricTemplate(
        subject_id=subject_id, face_template=encrypted.face,
        fingerprint_template=encrypted.fingerprint,
        face_nonce=encrypted.face_nonce,
        fingerprint_nonce=encrypted.fingerprint_nonce,
        key_version=encrypted.key_version, model_version=MODEL_VERSION,
    ))
    db.add(Account(
        client_id=client.id, account_number=f"DEMO-{uuid4().hex[:16].upper()}",
        balance=opening_balance, daily_limit=Decimal("2000.00"),
    ))
    totp_secret = generate_secret()
    ciphertext, key_version = encrypt_client_secret(client.id, totp_secret.encode("ascii"))
    db.add(TotpSecret(client_id=client.id, ciphertext=ciphertext, key_version=key_version))
    # Audit convention: subject_id is always the client id, never the
    # pseudonym (which would link the two in the journal, E2-7).
    record(db, "enrollment_created", actor_id=actor_id, subject_id=client.id)
    try:
        db.commit()
    except IntegrityError as exc:
        db.rollback()
        raise HTTPException(409, "CNIE already enrolled") from exc
    # E3-8: the account label shown in the authenticator app (and encoded in
    # the QR) is the opaque client_id, never the CNIE or any other personal field.
    uri = provisioning_uri(totp_secret, account_name=client.id)
    return client, uri
