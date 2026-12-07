import os
from decimal import Decimal


def database_url() -> str:
    return os.getenv("DATABASE_URL", "postgresql+psycopg://atm:atm@localhost:5432/atm")


def allow_test_cipher() -> bool:
    """Never enable this for real subjects or a public deployment."""
    return os.getenv("ALLOW_INSECURE_TEST_CIPHER") == "1"


CHALLENGE_TTL_SECONDS = 120
SESSION_TTL_SECONDS = 180
MAX_ATTEMPTS = 3
TOTP_THRESHOLD = Decimal(os.getenv("TOTP_THRESHOLD_DH", "1000"))
