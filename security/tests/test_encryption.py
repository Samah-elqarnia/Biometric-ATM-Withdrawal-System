import base64
import json
import os

import pytest

from security.encryption import aes_encryption
from security.encryption.key_management import (
    EncryptionKey,
    active_key,
    generate_key,
    generate_key_b64,
    key_for,
    validate_key_material,
)
from security.errors import IntegrityError, SecurityConfigurationError

KEY = b"k" * 32


def test_roundtrip_returns_original_plaintext():
    ciphertext, nonce = aes_encryption.encrypt(KEY, b"template-bytes")
    assert aes_encryption.decrypt(KEY, ciphertext, nonce) == b"template-bytes"
    assert len(nonce) == aes_encryption.NONCE_BYTES
    assert len(ciphertext) > len(b"template-bytes")


def test_every_encryption_uses_a_distinct_nonce():
    nonces = {aes_encryption.encrypt(KEY, b"same")[1] for _ in range(50)}
    assert len(nonces) == 50


def test_aad_binds_ciphertext_to_its_owner():
    aad = aes_encryption.template_aad(
        subject_id="subject-a", modality="face", key_version="v1"
    )
    ciphertext, nonce = aes_encryption.encrypt(KEY, b"template", aad=aad)
    other = aes_encryption.template_aad(
        subject_id="subject-b", modality="face", key_version="v1"
    )
    with pytest.raises(IntegrityError):
        aes_encryption.decrypt(KEY, ciphertext, nonce, aad=other)


def test_tampered_ciphertext_and_wrong_key_are_refused():
    ciphertext, nonce = aes_encryption.encrypt(KEY, b"template")
    tampered = bytearray(ciphertext)
    tampered[0] ^= 0x01
    with pytest.raises(IntegrityError):
        aes_encryption.decrypt(KEY, bytes(tampered), nonce)
    with pytest.raises(IntegrityError):
        aes_encryption.decrypt(b"x" * 32, ciphertext, nonce)


def test_malformed_nonce_and_truncated_ciphertext_are_refused():
    ciphertext, _ = aes_encryption.encrypt(KEY, b"template")
    with pytest.raises(IntegrityError):
        aes_encryption.decrypt(KEY, ciphertext, b"short")
    with pytest.raises(IntegrityError):
        aes_encryption.decrypt(KEY, b"tiny", b"n" * 12)


def test_envelope_roundtrip_and_rejection():
    ciphertext, nonce = aes_encryption.encrypt(KEY, b"totp-secret")
    blob = aes_encryption.wrap(nonce, ciphertext)
    recovered_ct, recovered_nonce = aes_encryption.unwrap(blob)
    assert aes_encryption.decrypt(KEY, recovered_ct, recovered_nonce) == b"totp-secret"
    with pytest.raises(IntegrityError):
        aes_encryption.unwrap(b"XXXX" + blob[4:])


def test_key_management_is_versioned_and_fails_closed():
    # The active version comes from the environment so this test also holds when
    # it runs in the same session as the backend suite (which uses "test-v1").
    version = os.environ["TEMPLATE_KEY_VERSION"]
    key = active_key()
    assert key.version == version
    expected = base64.b64decode(
        json.loads(os.environ["TEMPLATE_ENCRYPTION_KEYS"])[version]
    )
    assert key.material == expected
    assert key_for(version) == key
    with pytest.raises(SecurityConfigurationError):
        key_for("v-unknown")
    with pytest.raises(SecurityConfigurationError):
        validate_key_material(b"short")
    assert len(generate_key()) == 32
    assert len(base64.b64decode(generate_key_b64())) == 32
    assert EncryptionKey(version="v1", material=KEY).aad_version == b"v1"
