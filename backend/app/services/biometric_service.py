from biometrics.api import (
    extract_face_template,
    extract_fingerprint_template,
    verify_biometrics,
)
from biometrics.errors import BiometricError
from fastapi import HTTPException

from backend.app.services.template_cipher import TemplateCipher


def templates(face: bytes, fingerprint: bytes, cipher: TemplateCipher) -> tuple[bytes, bytes]:
    try:
        return (
            cipher.encrypt(extract_face_template(face)),
            cipher.encrypt(extract_fingerprint_template(fingerprint)),
        )
    except BiometricError as exc:
        raise HTTPException(422, {"code": exc.code, "message": str(exc)}) from exc


def verify(
    face: bytes, fingerprint: bytes, enrolled_face: bytes,
    enrolled_fingerprint: bytes, cipher: TemplateCipher,
) -> bool:
    try:
        result = verify_biometrics(
            face, fingerprint, cipher.decrypt(enrolled_face),
            cipher.decrypt(enrolled_fingerprint),
        )
    except BiometricError as exc:
        raise HTTPException(422, {"code": exc.code, "message": str(exc)}) from exc
    # Scores must never be returned to the browser.
    return result["decision"] == "accepted"
