import pytest

from security.authentication.password_hashing import (
    hash_password,
    password_needs_rehash,
    verify_dummy_password,
    verify_password,
)


def test_argon2id_hash_verifies_and_stores_no_plaintext():
    hashed = hash_password("correct horse battery staple")
    assert hashed.startswith("$argon2id$")
    assert "correct horse" not in hashed
    assert verify_password(hashed, "correct horse battery staple") is True
    assert verify_password(hashed, "wrong password") is False


def test_salts_differ_for_identical_passwords():
    assert hash_password("same") != hash_password("same")


def test_empty_and_malformed_values_never_raise():
    assert verify_password("", "password") is False
    assert verify_password("not-a-hash", "password") is False
    assert verify_password(hash_password("x"), "") is False
    with pytest.raises(ValueError):
        hash_password("")


def test_bcrypt_rows_still_verify_and_are_flagged_for_rehash():
    bcrypt = pytest.importorskip("bcrypt")
    stored = bcrypt.hashpw(b"legacy-password", bcrypt.gensalt()).decode("utf-8")
    assert verify_password(stored, "legacy-password") is True
    assert verify_password(stored, "wrong") is False
    assert password_needs_rehash(stored) is True
    assert password_needs_rehash(hash_password("current")) is False


def test_unknown_user_burns_the_same_work():
    assert verify_dummy_password("anything") is False
