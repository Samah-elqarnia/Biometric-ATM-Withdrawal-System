"""AES-256-GCM authenticated encryption.

A fresh random 96-bit nonce is generated for every encryption; the nonce and
the authentication tag travel with the ciphertext. The caller passes
additional authenticated data (AAD) that binds the ciphertext to its owner and
modality, so a valid template copied onto another subject no longer decrypts.
"""

from __future__ import annotations

import os

from cryptography.exceptions import InvalidTag
from cryptography.hazmat.primitives.ciphers.aead import AESGCM

from security.errors import IntegrityError

NONCE_BYTES = 12
TAG_BYTES = 16
ENVELOPE_MAGIC = b"BTM1"


def encrypt(
    key: bytes, plaintext: bytes, *, aad: bytes = b""
) -> tuple[bytes, bytes]:
    """Return ``(ciphertext_with_tag, nonce)``."""
    nonce = os.urandom(NONCE_BYTES)
    ciphertext = AESGCM(key).encrypt(nonce, plaintext, aad)
    return ciphertext, nonce


def decrypt(
    key: bytes, ciphertext: bytes, nonce: bytes, *, aad: bytes = b""
) -> bytes:
    if len(nonce) != NONCE_BYTES:
        raise IntegrityError("Ciphertext nonce is malformed")
    if len(ciphertext) < TAG_BYTES:
        raise IntegrityError("Ciphertext is truncated")
    try:
        return AESGCM(key).decrypt(nonce, ciphertext, aad)
    except InvalidTag as exc:
        raise IntegrityError("Template authentication tag is invalid") from exc


def wrap(nonce: bytes, ciphertext: bytes) -> bytes:
    """Self-describing envelope for exports or columns without a nonce field."""
    if len(nonce) != NONCE_BYTES:
        raise IntegrityError("Ciphertext nonce is malformed")
    return ENVELOPE_MAGIC + nonce + ciphertext


def unwrap(blob: bytes) -> tuple[bytes, bytes]:
    if not blob.startswith(ENVELOPE_MAGIC):
        raise IntegrityError("Unknown ciphertext envelope")
    body = blob[len(ENVELOPE_MAGIC):]
    if len(body) < NONCE_BYTES + TAG_BYTES:
        raise IntegrityError("Ciphertext is truncated")
    return body[NONCE_BYTES:], body[:NONCE_BYTES]


def template_aad(*, subject_id: str, modality: str, key_version: str) -> bytes:
    """AAD binding a template to one subject, one modality and one key version."""
    return f"template\x00{subject_id}\x00{modality}\x00{key_version}".encode("utf-8")


def totp_aad(*, client_id: str, key_version: str) -> bytes:
    return f"totp\x00{client_id}\x00{key_version}".encode("utf-8")
