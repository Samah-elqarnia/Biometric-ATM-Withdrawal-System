"""AES-256-GCM protection for biometric templates and TOTP secrets.

Every encryption draws a fresh 96-bit nonce, stored next to the ciphertext
(column ``face_nonce`` / ``fingerprint_nonce``, or inside the envelope for TOTP
secrets). The additional authenticated data binds a ciphertext to its subject,
its modality and the key version, so a valid template copied onto another
subject no longer decrypts. Keys come from the environment only.
"""

from __future__ import annotations

from typing import Protocol

from fastapi import HTTPException

from security.encryption import aes_encryption
from security.encryption.key_management import EncryptionKey, active_key, key_for
from security.errors import SecurityError


class TemplateCipher(Protocol):
    key_version: str

    def encrypt(self, plaintext: bytes, *, aad: bytes = b"") -> tuple[bytes, bytes]:
        """Return ``(ciphertext_with_tag, nonce)``."""

    def decrypt(
        self,
        ciphertext: bytes,
        nonce: bytes,
        *,
        aad: bytes = b"",
        key_version: str | None = None,
    ) -> bytes: ...


class AesGcmTemplateCipher:
    def __init__(self, key: EncryptionKey) -> None:
        self._key = key

    @property
    def key_version(self) -> str:
        return self._key.version

    def encrypt(self, plaintext: bytes, *, aad: bytes = b"") -> tuple[bytes, bytes]:
        return aes_encryption.encrypt(self._key.material, plaintext, aad=aad)

    def decrypt(
        self,
        ciphertext: bytes,
        nonce: bytes,
        *,
        aad: bytes = b"",
        key_version: str | None = None,
    ) -> bytes:
        key = self._key if key_version in (None, self._key.version) else key_for(key_version)
        return aes_encryption.decrypt(key.material, ciphertext, nonce, aad=aad)


def get_cipher() -> TemplateCipher:
    try:
        return AesGcmTemplateCipher(active_key())
    except SecurityError as exc:
        raise HTTPException(exc.status_code, exc.as_detail()) from exc


def template_aad(*, subject_id: str, modality: str, key_version: str) -> bytes:
    return aes_encryption.template_aad(
        subject_id=subject_id, modality=modality, key_version=key_version
    )


def encrypt_client_secret(client_id: str, secret: bytes) -> tuple[bytes, str]:
    """Encrypt a TOTP secret into a self-describing envelope; return both parts."""
    try:
        key = active_key()
        ciphertext, nonce = aes_encryption.encrypt(
            key.material,
            secret,
            aad=aes_encryption.totp_aad(client_id=client_id, key_version=key.version),
        )
    except SecurityError as exc:
        raise HTTPException(exc.status_code, exc.as_detail()) from exc
    return aes_encryption.wrap(nonce, ciphertext), key.version


def decrypt_client_secret(client_id: str, blob: bytes, key_version: str) -> bytes:
    try:
        ciphertext, nonce = aes_encryption.unwrap(blob)
        key = key_for(key_version)
        return aes_encryption.decrypt(
            key.material,
            ciphertext,
            nonce,
            aad=aes_encryption.totp_aad(client_id=client_id, key_version=key.version),
        )
    except SecurityError as exc:
        raise HTTPException(
            422, {"code": "SECRET_INTEGRITY", "message": "Protected secret is not readable"}
        ) from exc


__all__ = [
    "AesGcmTemplateCipher",
    "TemplateCipher",
    "decrypt_client_secret",
    "encrypt_client_secret",
    "get_cipher",
    "template_aad",
]
