from fastapi import HTTPException
from sqlalchemy import select
from sqlalchemy.orm import Session

from backend.app.models import Account, BiometricTemplate, Client, SubjectLink
from backend.app.services.biometric_service import templates
from backend.app.services.template_cipher import TemplateCipher


def account_status(db: Session, account_id: str, status: str) -> None:
    account = db.get(Account, account_id)
    if not account:
        raise HTTPException(404, "Account not found")
    client = db.get(Client, account.client_id)
    if client.status == "revoked":
        raise HTTPException(409, "Revoked client cannot be reactivated")
    account.status = client.status = status
    db.commit()


def get_template(db: Session, template_id: str) -> tuple[BiometricTemplate, Client]:
    template = db.get(BiometricTemplate, template_id)
    if not template or template.status != "active":
        raise HTTPException(404, "Active template not found")
    link = db.get(SubjectLink, template.subject_id)
    return template, db.get(Client, link.client_id)


def update_template(
    db: Session, template_id: str, face: bytes, fingerprint: bytes,
    cipher: TemplateCipher,
) -> None:
    template, client = get_template(db, template_id)
    if client.status != "active":
        raise HTTPException(403, "Client is not active")
    template.face_template, template.fingerprint_template = templates(
        face, fingerprint, cipher
    )
    db.commit()


def revoke_template(db: Session, template_id: str) -> None:
    template, client = get_template(db, template_id)
    client.status = "revoked"
    account = db.scalar(select(Account).where(Account.client_id == client.id))
    account.status = "suspended"
    # Remove the protected templates themselves; retain a non-biometric tombstone.
    template.face_template = b""
    template.fingerprint_template = b""
    template.face_nonce = None
    template.fingerprint_nonce = None
    template.status = "revoked"
    db.commit()
