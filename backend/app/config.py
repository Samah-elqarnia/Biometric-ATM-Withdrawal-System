import os
from decimal import Decimal


def database_url() -> str:
    return os.getenv("DATABASE_URL", "postgresql+psycopg://atm:atm@localhost:5432/atm")


CHALLENGE_TTL_SECONDS = 120
SESSION_TTL_SECONDS = 180
MAX_ATTEMPTS = 3
TOTP_THRESHOLD = Decimal(os.getenv("TOTP_THRESHOLD_DH", "1000"))


def metrics_enabled() -> bool:
    """Synthetic evaluation metrics are a development-only dashboard."""
    return os.getenv("ENABLE_EVALUATION_METRICS") == "1"
