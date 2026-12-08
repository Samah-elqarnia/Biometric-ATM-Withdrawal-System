"""E2-11: every amount in a response is a string with exactly 2 decimals."""

from backend.app.tests.test_verification import verify


def test_challenge_amount_has_two_decimals(context, enrolled):
    http = context["http"]
    for sent, expected in ((100, "100.00"), ("100", "100.00"), (99.5, "99.50"), ("12.30", "12.30")):
        response = http.post("/auth/challenge", json={"identifier": enrolled["id"], "amount": sent})
        assert response.status_code == 200, response.text
        assert response.json()["amount"] == expected


def test_withdrawal_and_idempotent_replay_have_the_same_amount(context, enrolled, sign):
    http = context["http"]
    issued = http.post(
        "/auth/challenge", json={"identifier": enrolled["id"], "amount": 300},
    ).json()
    session_id = verify(context, enrolled, issued).json()["verification_id"]
    # Amount without decimals in the request ("300"), signed like the ATM signs it.
    payload = {
        "client_id": enrolled["id"], "account_id": issued["account_id"],
        "challenge_id": issued["challenge_id"], "session_id": session_id,
        "amount": "300", "idempotency_key": "amount-format-key",
    }
    # The ATM signs the canonical 2-decimal amount (see security canonical_amount).
    headers = {"X-Transaction-Signature": sign({**payload, "amount": "300.00"})}
    first = http.post("/withdrawals/authorize", json=payload, headers=headers)
    replay = http.post("/withdrawals/authorize", json=payload, headers=headers)
    assert first.status_code == replay.status_code == 200, first.text
    assert first.json()["amount"] == replay.json()["amount"] == "300.00"
    assert first.json() == replay.json()
    history = http.get(f"/clients/{enrolled['id']}/transactions").json()
    assert history[0]["amount"] == "300.00"


def test_alternative_amount_and_replay(context, enrolled):
    http = context["http"]
    payload = {
        "client_id": enrolled["id"], "account_id": enrolled["account"].id,
        "amount": "300", "idempotency_key": "alt-amount-format", "cnie_checked": True,
    }
    first = http.post("/withdrawals/alternative", json=payload)
    replay = http.post("/withdrawals/alternative", json=payload)
    assert first.status_code == replay.status_code == 200, first.text
    assert first.json()["amount"] == replay.json()["amount"] == "300.00"
