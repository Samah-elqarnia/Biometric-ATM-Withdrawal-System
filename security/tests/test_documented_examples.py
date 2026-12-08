"""E3-11: the signed-string examples of docs/api.md and security/README.md are exact.

The values are recomputed with the real code, and each one must appear verbatim
in both documents: the documentation cannot drift from the implementation.
"""

from decimal import Decimal
from pathlib import Path

import pytest

from security.authentication.atm_auth import canonical_request, sign_request
from security.transaction_security.transaction_integrity import (
    canonical_payload,
    sign_digest,
    transaction_digest,
)

ROOT = Path(__file__).resolve().parents[2]
DOCS = [ROOT / "docs" / "api.md", ROOT / "security" / "README.md"]

SECRET = "demo-atm-secret-0123456789abcdef0123456789abcdef"
FIELDS = {
    "client_id": "11111111-1111-4111-8111-111111111111",
    "account_id": "22222222-2222-4222-8222-222222222222",
    "session_id": "33333333-3333-4333-8333-333333333333",
    "challenge_id": "44444444-4444-4444-8444-444444444444",
    "atm_id": "55555555-5555-4555-8555-555555555555",
    "idempotency_key": "demo-key-0001",
}
CANONICAL_TEXT = "\n".join([
    "withdrawal",
    "account_id=22222222-2222-4222-8222-222222222222",
    "amount=300.00",
    "atm_id=55555555-5555-4555-8555-555555555555",
    "challenge_id=44444444-4444-4444-8444-444444444444",
    "client_id=11111111-1111-4111-8111-111111111111",
    "idempotency_key=demo-key-0001",
    "session_id=33333333-3333-4333-8333-333333333333",
])
DIGEST = "7a57f7ee05ad061fc7446e2e6c4f1f8f0c28f2e2d8bd9fdc1df93fd85be0e75e"
TRANSACTION_SIGNATURE = "681d1534db5f51671c011f15098a53b3a7047b95a8b36c3fd9ec7463fc19fecc"
REQUEST = ("55555555-5555-4555-8555-555555555555", 1700000000,
           "0123456789abcdef0123456789abcdef", "POST", "/withdrawals/authorize")
REQUEST_TEXT = ("55555555-5555-4555-8555-555555555555\\n1700000000\\n"
                "0123456789abcdef0123456789abcdef\\nPOST\\n/withdrawals/authorize")
REQUEST_SIGNATURE = "a0f43aa65717b0d1f89965222bf7d81d0aa6b6838deb5673c59985261700723c"


def test_transaction_example_is_what_the_code_computes():
    # The server parses the JSON amount (300) as a Decimal and writes 2 decimals.
    fields = {name: value for name, value in FIELDS.items()}
    payload = canonical_payload("withdrawal", {**fields, "amount": Decimal("300")})
    assert payload.decode("utf-8") == CANONICAL_TEXT
    digest = transaction_digest(kind="withdrawal", amount=Decimal("300"), **fields)
    assert digest == DIGEST
    assert sign_digest(SECRET, digest) == TRANSACTION_SIGNATURE
    # Signing "300" instead of "300.00" gives another digest: 422 on the server.
    assert transaction_digest(kind="withdrawal", amount="300", **fields) != DIGEST


def test_request_example_is_what_the_code_computes():
    text = canonical_request(*REQUEST).decode("utf-8")
    assert text == REQUEST_TEXT.replace("\\n", "\n")
    assert sign_request(SECRET, *REQUEST) == REQUEST_SIGNATURE


@pytest.mark.parametrize("doc", DOCS, ids=lambda path: path.name)
def test_documents_show_exactly_these_values(doc):
    text = doc.read_text(encoding="utf-8")
    for value in (SECRET, DIGEST, TRANSACTION_SIGNATURE, REQUEST_TEXT, REQUEST_SIGNATURE,
                  *FIELDS.values()):
        assert value in text, (doc.name, value)
    assert CANONICAL_TEXT in text
    # The old, wrong separator is gone.
    assert "atm_id | timestamp" not in text and "atm_id \\| timestamp" not in text
