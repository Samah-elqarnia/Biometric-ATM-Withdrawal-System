import hashlib

from fastapi import HTTPException
from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from backend.app.models import Account, BiometricTemplate, Client, SubjectLink, TotpSecret
from backend.app.services.audit_service import record
from backend.app.services.biometric_service import templates
from backend.app.services.template_cipher import TemplateCipher


def account_status(
    db: Session, account_id: str, status: str, *, actor_id: str,
) -> None:
    account = db.get(Account, account_id)
    if not account:
        raise HTTPException(404, "Account not found")
    client = db.get(Client, account.client_id)
    if client.status in ("revoked", "deleted"):
        raise HTTPException(409, "Revoked client cannot be reactivated")
    account.status = client.status = status
    if status == "active":
        # A supervisor reactivation also clears the biometric failure counter (E2-3).
        client.failed_verifications = 0
        client.last_failed_at = None
    record(
        db, f"client_{status}", actor_id=actor_id, subject_id=client.id,
        detail=account.id,
    )
    db.commit()


def get_template(db: Session, template_id: str) -> tuple[BiometricTemplate, Client]:
    template = db.get(BiometricTemplate, template_id)
    if not template or template.status != "active":
        raise HTTPException(404, "Active template not found")
    link = db.get(SubjectLink, template.subject_id)
    return template, db.get(Client, link.client_id)


def update_template(
    db: Session, template_id: str, face: bytes, fingerprint: bytes,
    cipher: TemplateCipher, *, actor_id: str,
) -> None:
    template, client = get_template(db, template_id)
    if client.status != "active":
        raise HTTPException(403, "Client is not active")
    encrypted = templates(face, fingerprint, cipher, template.subject_id)
    template.face_template = encrypted.face
    template.face_nonce = encrypted.face_nonce
    template.fingerprint_template = encrypted.fingerprint
    template.fingerprint_nonce = encrypted.fingerprint_nonce
    template.key_version = encrypted.key_version
    # E2-15: the new template was produced by the current extractor; keep its
    # model version with it, so a replaced template never claims the old one.
    template.model_version = encrypted.model_version
    record(
        db, "template_updated", actor_id=actor_id, subject_id=client.id,
        detail=template.id,
    )
    db.commit()


def revoke_template(db: Session, template_id: str, *, actor_id: str) -> None:
    template, client = get_template(db, template_id)
    # E2-15: anonymise the CNIE like a deletion does, so the same person can be
    # enrolled again. The row stays (tombstone) for the account, transaction and
    # audit foreign keys; the name is kept for the audit trail only.
    client.cnie = "revoked-" + hashlib.sha256(client.id.encode()).hexdigest()[:20]
    client.status = "revoked"
    account = db.scalar(select(Account).where(Account.client_id == client.id))
    account.status = "suspended"
    # Remove the protected templates themselves; retain a non-biometric tombstone.
    template.face_template = b""
    template.fingerprint_template = b""
    template.face_nonce = None
    template.fingerprint_nonce = None
    template.status = "revoked"
    record(
        db, "template_revoked", actor_id=actor_id, subject_id=client.id,
        detail=template.id,
    )
    db.commit()


def delete_client(db: Session, client_id: str, *, actor_id: str) -> None:
    """Delete a client: remove biometric data, anonymise the civil identity.

    Templates, the pseudonym link and the TOTP secret are deleted. The ``clients``
    row is kept (anonymised, status ``deleted``) so the foreign keys of accounts,
    challenges and transactions, and the audit trail, stay intact. Everything
    happens in one transaction; deleting an already deleted client changes nothing
    and is not audited again.
    """
    client = db.get(Client, client_id)
    if client is None:
        raise HTTPException(404, "Client not found")
    if client.status == "deleted":
        return
    try:
        link = db.scalar(select(SubjectLink).where(SubjectLink.client_id == client.id))
        if link is not None:
            db.execute(delete(BiometricTemplate).where(
                BiometricTemplate.subject_id == link.subject_id))
            db.delete(link)
        db.execute(delete(TotpSecret).where(TotpSecret.client_id == client.id))
        account = db.scalar(select(Account).where(Account.client_id == client.id))
        if account is not None:
            account.status = "suspended"
        client.first_name = client.last_name = "deleted"
        # Unique and not derived from the real CNIE: a hash of the internal id only.
        client.cnie = "deleted-" + hashlib.sha256(client.id.encode()).hexdigest()[:20]
        client.phone = client.email = ""
        client.status = "deleted"
        client.failed_verifications = 0
        client.last_failed_at = None
        record(db, "client_deleted", actor_id=actor_id, subject_id=client.id)
        db.commit()
    except Exception:
        db.rollback()
        raise
