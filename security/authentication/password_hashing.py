"""Password hashing: Argon2id preferred, bcrypt accepted for legacy rows.

Hashes are self-describing (``$argon2id$...`` or ``$2b$...``), so verification
picks the right function and a rehash can be scheduled after a successful
login. Plaintext passwords are never stored, logged or returned.
"""

from __future__ import annotations

from argon2 import PasswordHasher
from argon2.exceptions import InvalidHashError, VerificationError, VerifyMismatchError
from argon2.low_level import Type

# OWASP-style parameters: 19 MiB memory, 2 iterations, parallelism 1.
_HASHER = PasswordHasher(
    time_cost=2,
    memory_cost=19456,
    parallelism=1,
    hash_len=32,
    salt_len=16,
    type=Type.ID,
)

_BCRYPT_PREFIXES = ("$2a$", "$2b$", "$2y$")


def hash_password(password: str) -> str:
    if not isinstance(password, str) or not password:
        raise ValueError("Password must be a non-empty string")
    return _HASHER.hash(password)


def verify_password(stored_hash: str, password: str) -> bool:
    """Constant behaviour on every input: ``False`` instead of raising."""
    if not stored_hash or not password:
        return False
    if stored_hash.startswith("$argon2"):
        try:
            return _HASHER.verify(stored_hash, password)
        except (VerifyMismatchError, VerificationError, InvalidHashError):
            return False
    if stored_hash.startswith(_BCRYPT_PREFIXES):
        return _verify_bcrypt(stored_hash, password)
    return False


def _verify_bcrypt(stored_hash: str, password: str) -> bool:
    try:
        import bcrypt
    except ImportError:  # pragma: no cover - dependency declared in requirements
        return False
    try:
        return bcrypt.checkpw(password.encode("utf-8"), stored_hash.encode("utf-8"))
    except ValueError:
        return False


def password_needs_rehash(stored_hash: str) -> bool:
    """True when the row is bcrypt or uses weaker Argon2 parameters."""
    if not stored_hash.startswith("$argon2"):
        return True
    try:
        return _HASHER.check_needs_rehash(stored_hash)
    except InvalidHashError:
        return True


def verify_dummy_password(password: str) -> bool:
    """Burn the same work for an unknown username, to avoid a timing oracle."""
    hash_password(password or "dummy-password")
    return False
