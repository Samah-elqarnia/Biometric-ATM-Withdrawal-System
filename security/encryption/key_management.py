"""Versioned AES-256 key management.

Keys live in the environment only. A template stores the version that
encrypted it, so rotating the active key keeps old rows readable and never
requires decrypting and rewriting data in a migration step.
"""

from __future__ import annotations

import base64
import os
from dataclasses import dataclass

from security.config import (
    active_template_key_version,
    template_keys,
)
from security.errors import SecurityConfigurationError

KEY_BYTES = 32


@dataclass(frozen=True)
class EncryptionKey:
    version: str
    material: bytes

    def __post_init__(self) -> None:
        validate_key_material(self.material)

    @property
    def aad_version(self) -> bytes:
        return self.version.encode("utf-8")


def validate_key_material(material: bytes) -> None:
    if not isinstance(material, (bytes, bytearray)) or len(material) != KEY_BYTES:
        raise SecurityConfigurationError(
            f"An AES-256 key must be exactly {KEY_BYTES} bytes"
        )


def load_keys() -> dict[str, EncryptionKey]:
    return {
        version: EncryptionKey(version=version, material=material)
        for version, material in template_keys().items()
    }


def active_key() -> EncryptionKey:
    version = active_template_key_version()
    return EncryptionKey(version=version, material=template_keys()[version])


def key_for(version: str) -> EncryptionKey:
    """Look up a stored version; an unknown version fails closed, no fallback."""
    keys = load_keys()
    try:
        return keys[version]
    except KeyError as exc:
        raise SecurityConfigurationError(
            f"No template key configured for version {version!r}"
        ) from exc


def generate_key() -> bytes:
    return os.urandom(KEY_BYTES)


def generate_key_b64() -> str:
    """For provisioning: ``python -m security.encryption.key_management``."""
    return base64.b64encode(generate_key()).decode("ascii")


if __name__ == "__main__":  # pragma: no cover - operator helper
    print(generate_key_b64())
