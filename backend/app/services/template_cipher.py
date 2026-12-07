"""Cipher boundary for Student 3's AES-256-GCM implementation."""

from typing import Protocol

from fastapi import HTTPException

from backend.app.config import allow_test_cipher


class TemplateCipher(Protocol):
    def encrypt(self, plaintext: bytes) -> bytes: ...

    def decrypt(self, ciphertext: bytes) -> bytes: ...


class TestOnlyCipher:
    """No protection: can only be used for disposable synthetic test data."""

    def encrypt(self, plaintext: bytes) -> bytes:
        if not allow_test_cipher():
            raise RuntimeError("Unencrypted test templates disabled; integrate AES-GCM first")
        return bytes(plaintext)

    def decrypt(self, ciphertext: bytes) -> bytes:
        if not allow_test_cipher():
            raise RuntimeError("Unencrypted test templates disabled; integrate AES-GCM first")
        return bytes(ciphertext)


def get_cipher() -> TemplateCipher:
    if not allow_test_cipher():
        raise HTTPException(503, "Template encryption not integrated; test-only mode disabled")
    return TestOnlyCipher()
