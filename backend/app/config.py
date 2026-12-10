import os
from decimal import Decimal, InvalidOperation


def database_url() -> str:
    return os.getenv("DATABASE_URL", "postgresql+psycopg://atm:atm@localhost:5432/atm")


#: Default challenge lifetime; CHALLENGE_TTL_SECONDS overrides it (see challenge_ttl_seconds).
CHALLENGE_TTL_SECONDS = 120
SESSION_TTL_SECONDS = 180
MAX_ATTEMPTS = 3
TOTP_THRESHOLD = Decimal(os.getenv("TOTP_THRESHOLD_DH", "1000"))


def _positive_int(name: str, default: str) -> int:
    """Integer >= 1 from the environment; anything else raises ValueError."""
    raw = os.getenv(name, default).strip() or default
    if not raw.isdigit() or int(raw) < 1:
        raise ValueError(f"{name} must be an integer >= 1")
    return int(raw)


def challenge_ttl_seconds() -> int:
    """Challenge lifetime in seconds (P2-009); default 120, unchanged.

    ``CHALLENGE_TTL_SECONDS`` must be an integer between 1 and 86400. Anything else raises
    ``ValueError``; /auth/challenge then answers 500 ``server_misconfigured``
    and no challenge is issued (no silent fallback to the default).
    """
    value = _positive_int("CHALLENGE_TTL_SECONDS", str(CHALLENGE_TTL_SECONDS))
    if value > 86400:
        raise ValueError("CHALLENGE_TTL_SECONDS must be <= 86400")
    return value


def docs_enabled() -> bool:
    """Interactive docs and OpenAPI schema (P2-011); enabled unless ENABLE_API_DOCS=0."""
    return os.getenv("ENABLE_API_DOCS", "1").strip() != "0"


def client_max_failed_verifications() -> int:
    """Biometric failures allowed per client before branch fallback (E2-3)."""
    return _positive_int("CLIENT_MAX_FAILED_VERIFICATIONS", "3")


def client_failed_window_seconds() -> int:
    """Failures older than this (since the last failure) no longer count."""
    return _positive_int("CLIENT_FAILED_WINDOW_SECONDS", "900")


def cors_origins() -> list[str]:
    """Browser origins allowed by CORS (E2-1); empty = no CORS middleware.

    ``CORS_ORIGINS`` is a comma-separated list. ``*`` is never accepted: the
    portals are meant to be served from the API's own origin (nginx, Vite proxy).
    """
    origins = [o.strip() for o in os.getenv("CORS_ORIGINS", "").split(",") if o.strip()]
    if "*" in origins:
        raise ValueError("CORS_ORIGINS must list explicit origins, never '*'")
    return origins


def metrics_enabled() -> bool:
    """Synthetic evaluation metrics are a development-only dashboard."""
    return os.getenv("ENABLE_EVALUATION_METRICS") == "1"


#: Largest value a NUMERIC(14, 2) column can hold.
_MAX_AMOUNT = Decimal("999999999999.99")


def demo_initial_balance() -> Decimal:
    """FICTIONAL opening balance of accounts created at enrollment (demo only).

    ``DEMO_INITIAL_BALANCE`` defaults to ``0.00`` (historical behaviour). It
    must be a finite decimal >= 0 with at most 2 decimals that fits
    NUMERIC(14, 2); anything else raises ``ValueError`` and the enrollment is
    refused (500) before anything is written.
    """
    raw = os.getenv("DEMO_INITIAL_BALANCE", "0.00").strip() or "0.00"
    try:
        value = Decimal(raw)
    except InvalidOperation:
        value = None
    if (
        value is None or not value.is_finite() or value < 0
        or value > _MAX_AMOUNT or value.as_tuple().exponent < -2
    ):
        raise ValueError(
            "DEMO_INITIAL_BALANCE must be a decimal >= 0 with at most 2 decimals"
        )
    return value.quantize(Decimal("0.01")) + Decimal("0")  # "-0" -> "0.00"


def enable_identification() -> bool:
    """Feature flag (read-only here): 1:N identification; off unless explicitly enabled."""
    return os.getenv("ENABLE_IDENTIFICATION", "").strip().lower() in {"1", "true", "yes", "on"}


def persistent_state_enabled() -> bool:
    """True (default) when ATM nonces and rate-limit counters live in the database.

    ``STATE_STORE=memory`` keeps them in process memory (unit tests, single
    throwaway process): they are then lost on restart.
    """
    return os.getenv("STATE_STORE", "database").strip().lower() != "memory"
