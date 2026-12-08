from dataclasses import dataclass

from fastapi import HTTPException

from biometrics.api import (
    extract_face_template,
    extract_fingerprint_template,
    verify_biometrics,
)
from biometrics.errors import BiometricError
from backend.app.models import BiometricTemplate
from backend.app.services.template_cipher import TemplateCipher, template_aad
from security.errors import SecurityError


@dataclass(frozen=True)
class EncryptedTemplates:
    face: bytes
    face_nonce: bytes
    fingerprint: bytes
    fingerprint_nonce: bytes
    key_version: str


def templates(
    face: bytes, fingerprint: bytes, cipher: TemplateCipher, subject_id: str
) -> EncryptedTemplates:
    """Extract and encrypt both modalities; distinct nonce per ciphertext."""
    try:
        face_template = extract_face_template(face)
        fingerprint_template = extract_fingerprint_template(fingerprint)
    except BiometricError as exc:
        raise HTTPException(422, {"code": exc.code, "message": str(exc)}) from exc
    try:
        face_ct, face_nonce = cipher.encrypt(
            face_template,
            aad=template_aad(
                subject_id=subject_id, modality="face", key_version=cipher.key_version
            ),
        )
        fingerprint_ct, fingerprint_nonce = cipher.encrypt(
            fingerprint_template,
            aad=template_aad(
                subject_id=subject_id,
                modality="fingerprint",
                key_version=cipher.key_version,
            ),
        )
    except SecurityError as exc:
        raise HTTPException(exc.status_code, exc.as_detail()) from exc
    return EncryptedTemplates(
        face=face_ct,
        face_nonce=face_nonce,
        fingerprint=fingerprint_ct,
        fingerprint_nonce=fingerprint_nonce,
        key_version=cipher.key_version,
    )


def _decrypt_template(
    template: BiometricTemplate, cipher: TemplateCipher
) -> tuple[bytes, bytes]:
    try:
        face = cipher.decrypt(
            template.face_template,
            template.face_nonce or b"",
            aad=template_aad(
                subject_id=template.subject_id,
                modality="face",
                key_version=template.key_version,
            ),
            key_version=template.key_version,
        )
        fingerprint = cipher.decrypt(
            template.fingerprint_template,
            template.fingerprint_nonce or b"",
            aad=template_aad(
                subject_id=template.subject_id,
                modality="fingerprint",
                key_version=template.key_version,
            ),
            key_version=template.key_version,
        )
    except SecurityError as exc:
        raise HTTPException(
            422, {"code": "TEMPLATE_INTEGRITY", "message": "Enrolled template failed its integrity check"}
        ) from exc
    return face, fingerprint


def verify(
    face: bytes,
    fingerprint: bytes,
    template: BiometricTemplate,
    cipher: TemplateCipher,
) -> bool:
    enrolled_face, enrolled_fingerprint = _decrypt_template(template, cipher)
    try:
        result = verify_biometrics(face, fingerprint, enrolled_face, enrolled_fingerprint)
    except BiometricError as exc:
        raise HTTPException(422, {"code": exc.code, "message": str(exc)}) from exc
    # Scores must never be returned to the browser.
    return result["decision"] == "accepted"
