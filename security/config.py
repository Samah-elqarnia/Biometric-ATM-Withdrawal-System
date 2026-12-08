"""Environment-backed security configuration.

Every secret is read from the process environment at call time, never from the
repository, and a missing or malformed value raises
:class:`SecurityConfigurationError`. There is no insecure default: a service
without keys refuses to start secured operations instead of silently
degrading.
"""

from __future__ import annotations

import base64
import binascii
import json
import os

from security.errors import SecurityConfigurationError

DEFAULT_KEY_VERSION = "v1"
MIN_SECRET_BYTES = 32


def _required(name: str) -> str:
    value = os.getenv(name, "").strip()
    if not value:
        raise SecurityConfigurationError(f"{name} must be set")
    return value


def _b64_32(name: str, value: str) -> bytes:
    try:
        raw = base64.b64decode(value, validate=True)
    except (binascii.Error, ValueError, TypeError) as exc:
        raise SecurityConfigurationError(f"{name} must be valid base64") from exc
    if len(raw) != 32:
        raise SecurityConfigurationError(f"{name} must decode to exactly 32 bytes")
    return raw


def _secret_bytes(name: str) -> bytes:
    value = _required(name).encode("utf-8")
    if len(value) < MIN_SECRET_BYTES:
        raise SecurityConfigurationError(
            f"{name} must be at least {MIN_SECRET_BYTES} bytes"
        )
    return value


def _positive_int(name: str, default: int) -> int:
    raw = os.getenv(name, "").strip()
    if not raw:
        return default
    try:
        value = int(raw)
    except ValueError as exc:
        raise SecurityConfigurationError(f"{name} must be an integer") from exc
    if value <= 0:
        raise SecurityConfigurationError(f"{name} must be positive")
    return value


# --- JWT -------------------------------------------------------------------

def jwt_secret() -> bytes:
    return _secret_bytes("JWT_SECRET")


def jwt_algorithm() -> str:
    # Asymmetric algorithms would change the key type; HS256 is the only one
    # accepted, both when signing and when verifying.
    return "HS256"


def jwt_issuer() -> str:
    return os.getenv("JWT_ISSUER", "biometric-atm")


def jwt_audience() -> str:
    return os.getenv("JWT_AUDIENCE", "biometric-atm-api")


def access_token_ttl_seconds() -> int:
    return _positive_int("JWT_TTL_SECONDS", 900)


def approval_token_ttl_seconds() -> int:
    return _positive_int("APPROVAL_TTL_SECONDS", 120)


# --- HMAC keys -------------------------------------------------------------

def audit_hmac_key() -> bytes:
    return _secret_bytes("AUDIT_HMAC_KEY")


def security_hmac_key() -> bytes:
    """Key for transaction and supervisor-approval signatures."""
    return _secret_bytes("SECURITY_HMAC_KEY")


# --- Template encryption keys ---------------------------------------------

def template_keys() -> dict[str, bytes]:
    """Versioned AES-256 keys, ``{"v1": <32 raw bytes>}``.

    ``TEMPLATE_ENCRYPTION_KEYS`` holds a JSON object of version -> base64 key so
    an old template stays readable during rotation. The single-key form
    (``TEMPLATE_ENCRYPTION_KEY`` + ``TEMPLATE_KEY_VERSION``) is accepted for
    local development.
    """
    raw = os.getenv("TEMPLATE_ENCRYPTION_KEYS", "").strip()
    if raw:
        try:
            parsed = json.loads(raw)
        except json.JSONDecodeError as exc:
            raise SecurityConfigurationError(
                "TEMPLATE_ENCRYPTION_KEYS must be a JSON object"
            ) from exc
        if not isinstance(parsed, dict) or not parsed:
            raise SecurityConfigurationError(
                "TEMPLATE_ENCRYPTION_KEYS must be a non-empty JSON object"
            )
        return {
            str(version): _b64_32(f"TEMPLATE_ENCRYPTION_KEYS[{version}]", value)
            for version, value in parsed.items()
        }
    single = _required("TEMPLATE_ENCRYPTION_KEY")
    version = os.getenv("TEMPLATE_KEY_VERSION", DEFAULT_KEY_VERSION).strip()
    if not version:
        raise SecurityConfigurationError("TEMPLATE_KEY_VERSION must be set")
    return {version: _b64_32("TEMPLATE_ENCRYPTION_KEY", single)}


def active_template_key_version() -> str:
    version = os.getenv(
        "TEMPLATE_KEY_VERSION", os.getenv("ACTIVE_TEMPLATE_KEY_VERSION", "")
    ).strip()
    keys = template_keys()
    if version:
        if version not in keys:
            raise SecurityConfigurationError(
                f"TEMPLATE_KEY_VERSION {version!r} is not in TEMPLATE_ENCRYPTION_KEYS"
            )
        return version
    if len(keys) == 1:
        return next(iter(keys))
    raise SecurityConfigurationError(
        "TEMPLATE_KEY_VERSION must name the active key when several are configured"
    )


# --- ATM device authentication --------------------------------------------

def atm_secrets() -> dict[str, str]:
    """``{"<atm id>": "<shared signing secret>"}``; identities never come from React."""
    raw = _required("ATM_KEYS")
    try:
        parsed = json.loads(raw)
    except json.JSONDecodeError as exc:
        raise SecurityConfigurationError("ATM_KEYS must be a JSON object") from exc
    if not isinstance(parsed, dict) or not parsed:
        raise SecurityConfigurationError("ATM_KEYS must be a non-empty JSON object")
    secrets: dict[str, str] = {}
    for atm_id, secret in parsed.items():
        if not isinstance(secret, str) or len(secret) < MIN_SECRET_BYTES:
            raise SecurityConfigurationError(
                f"ATM_KEYS[{atm_id}] must be a string of at least "
                f"{MIN_SECRET_BYTES} characters"
            )
        secrets[str(atm_id)] = secret
    return secrets


def atm_clock_skew_seconds() -> int:
    return _positive_int("ATM_CLOCK_SKEW_SECONDS", 30)


def atm_nonce_ttl_seconds() -> int:
    return _positive_int("ATM_NONCE_TTL_SECONDS", 180)


# --- TOTP ------------------------------------------------------------------

def totp_period() -> int:
    return _positive_int("TOTP_PERIOD_SECONDS", 30)


def totp_digits() -> int:
    return _positive_int("TOTP_DIGITS", 6)


def totp_window() -> int:
    """Accepted neighbouring steps; one step is one period of clock drift."""
    raw = os.getenv("TOTP_WINDOW", "").strip() or "1"
    try:
        value = int(raw)
    except ValueError as exc:
        raise SecurityConfigurationError("TOTP_WINDOW must be an integer") from exc
    if value < 0 or value > 2:
        raise SecurityConfigurationError("TOTP_WINDOW must be between 0 and 2")
    return value


def totp_issuer() -> str:
    return os.getenv("TOTP_ISSUER", "Biometric ATM (demo)")


# --- Rate limiting ---------------------------------------------------------

def login_max_attempts() -> int:
    return _positive_int("LOGIN_MAX_ATTEMPTS", 5)


def login_window_seconds() -> int:
    return _positive_int("LOGIN_WINDOW_SECONDS", 300)
