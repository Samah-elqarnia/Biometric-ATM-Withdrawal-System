"""Academic multimodal biometric package."""

from .api import (
    extract_face_template,
    extract_fingerprint_template,
    verify_biometrics,
)

__all__ = [
    "extract_face_template",
    "extract_fingerprint_template",
    "verify_biometrics",
]
