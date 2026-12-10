from dataclasses import dataclass

from fastapi import HTTPException

from biometrics.api import (
    extract_face_template,
    extract_fingerprint_template,
    verify_biometrics,
)
from biometrics.config import MODEL_VERSION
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
    # Version of the extractor that produced these templates (E2-15).
    model_version: str = MODEL_VERSION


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


def identify(
    face: bytes,
    fingerprint: bytes,
    candidates: list[BiometricTemplate],
    cipher: TemplateCipher,
) -> tuple[str, float] | None:
    """1:N identification: best accepted candidate as ``(subject_id, fused_score)``.

    Every candidate goes through the same fusion and decision as the 1:1 verification
    (``verify_biometrics``: face, fingerprint and fused thresholds). Every candidate is
    always scored (no early exit), so the duration does not reveal where a match sits.
    A template that fails its integrity check is skipped: it must not disclose
    anything about the gallery. A ranked list is never built.
    """
    best: tuple[str, float] | None = None
    for template in candidates:
        try:
            enrolled_face, enrolled_fingerprint = _decrypt_template(template, cipher)
        except HTTPException:
            continue
        try:
            result = verify_biometrics(face, fingerprint, enrolled_face, enrolled_fingerprint)
        except BiometricError as exc:
            raise HTTPException(422, {"code": exc.code, "message": str(exc)}) from exc
        if result["decision"] == "accepted" and (best is None or result["final_score"] > best[1]):
            best = (template.subject_id, result["final_score"])
    return best
