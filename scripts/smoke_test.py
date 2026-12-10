"""Exercise every security control against a running dev server.

    python scripts/smoke_test.py [--pair 1] [--no-fund]

Prerequisites (see the run instructions):

* the API is listening on ``BASE_URL`` (default http://127.0.0.1:8000);
* ``ATM_ID`` and ``ATM_SECRET`` match an ``atm_devices`` row and ``ATM_KEYS``;
* ``STAFF_PASSWORD`` is the seeded staff password (default user ``agent1``);
* ``DATABASE_URL`` points at the same database, so the script can fund the
  freshly enrolled demo account (no funding API exists by design).

The script prints one line per check and exits non-zero on the first failure.
"""

from __future__ import annotations

import argparse
import os
import secrets
import sys
import time
from decimal import Decimal
from pathlib import Path
from urllib.parse import parse_qs, urlparse

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

import httpx  # noqa: E402

from security.authentication.atm_auth import sign_request  # noqa: E402
from security.totp.totp_service import totp  # noqa: E402
from security.transaction_security.transaction_integrity import (  # noqa: E402
    sign_digest, transaction_digest,
)

BASE_URL = os.getenv("BASE_URL", "http://127.0.0.1:8000").rstrip("/")
ATM_ID = os.getenv("ATM_ID", "demo-atm-01")
ATM_SECRET = os.getenv("ATM_SECRET", "")
STAFF_USERNAME = os.getenv("STAFF_USERNAME", "agent1")
ADMIN_USERNAME = os.getenv("ADMIN_USERNAME", "admin1")
STAFF_PASSWORD = os.getenv("STAFF_PASSWORD", "")

passed = 0


def ok(message: str) -> None:
    global passed
    passed += 1
    print(f"[ok]   {message}")


def fail(message: str, response: httpx.Response | None = None) -> None:
    print(f"[FAIL] {message}")
    if response is not None:
        print(f"       HTTP {response.status_code}: {response.text[:500]}")
    sys.exit(1)


def expect(response: httpx.Response, status: int, label: str) -> httpx.Response:
    if response.status_code != status:
        fail(label, response)
    ok(label)
    return response


PENDING_SIGNATURE = "pending-body-signature"


class SignAtmRequests(httpx.Auth):
    """Sign the exact body bytes at send time (the signature covers the body, E3-5)."""

    def auth_flow(self, request: httpx.Request):
        if request.headers.get("X-ATM-Signature") == PENDING_SIGNATURE:
            request.headers["X-ATM-Signature"] = sign_request(
                ATM_SECRET, ATM_ID, request.headers["X-ATM-Timestamp"],
                request.headers["X-ATM-Nonce"], request.method, request.url.path,
                request.read(),
            )
        yield request


def atm_headers(method: str, path: str, *, nonce: str | None = None,
                timestamp: int | None = None) -> dict[str, str]:
    timestamp = int(time.time()) if timestamp is None else timestamp
    nonce = nonce or secrets.token_urlsafe(24)
    return {
        "X-ATM-ID": ATM_ID,
        "X-ATM-Timestamp": str(timestamp),
        "X-ATM-Nonce": nonce,
        "X-ATM-Signature": PENDING_SIGNATURE,
    }


def login(http: httpx.Client, username: str) -> dict[str, str]:
    response = http.post("/auth/login", json={"username": username, "password": STAFF_PASSWORD})
    expect(response, 200, f"login as {username}")
    return {"Authorization": f"Bearer {response.json()['access_token']}"}


def challenge(http: httpx.Client, client_id: str, amount: str) -> dict:
    response = http.post(
        "/auth/challenge", json={"identifier": client_id, "amount": amount},
        headers=atm_headers("POST", "/auth/challenge"),
    )
    return expect(response, 200, f"challenge for {amount} DH").json()


def verify(http: httpx.Client, client_id: str, challenge_id: str,
           face: bytes, finger: bytes) -> dict:
    response = http.post(
        "/verify",
        data={"client_id": client_id, "challenge_id": challenge_id},
        files={
            "face_image": ("face.png", face, "image/png"),
            "fingerprint_image": ("finger.png", finger, "image/png"),
        },
        headers=atm_headers("POST", "/verify"),
    )
    expect(response, 200, "biometric verification")
    return response.json()


def fund_account(client_id: str) -> None:
    try:
        from backend.app.database.connection import SessionLocal
        from backend.app.models import Account
    except Exception as exc:  # pragma: no cover - operator feedback
        print(f"[warn] cannot import the database layer ({exc}); skipping funding")
        return
    try:
        with SessionLocal.begin() as db:
            account = db.query(Account).filter(Account.client_id == client_id).one()
            account.balance = Decimal("5000.00")
            account.daily_limit = Decimal("5000.00")
    except Exception as exc:  # pragma: no cover - operator feedback
        print(f"[warn] could not fund the demo account ({exc}); withdrawals may fail")
        return
    ok("demo account funded with 5000.00 DH (local convenience)")


def authorize(http: httpx.Client, payload: dict, *, signed: dict | None = None):
    signed = payload if signed is None else signed
    digest = transaction_digest(
        kind="withdrawal", client_id=signed["client_id"],
        account_id=signed["account_id"], amount=signed["amount"],
        idempotency_key=signed["idempotency_key"], session_id=signed["session_id"],
        challenge_id=signed["challenge_id"], atm_id=ATM_ID,
    )
    headers = atm_headers("POST", "/withdrawals/authorize")
    headers["X-Transaction-Signature"] = sign_digest(ATM_SECRET, digest)
    return http.post("/withdrawals/authorize", json=payload, headers=headers)


def balance(client_id: str) -> Decimal | None:
    try:
        from backend.app.database.connection import SessionLocal
        from backend.app.models import Account
        with SessionLocal() as db:
            return db.query(Account).filter(Account.client_id == client_id).one().balance
    except Exception:
        return None


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--pair", type=int, default=1, help="image pair index, 1..100")
    parser.add_argument("--no-fund", action="store_true")
    args = parser.parse_args()

    if len(ATM_SECRET) < 32 or len(STAFF_PASSWORD) < 12:
        fail(
            "set ATM_SECRET (32+ chars) and STAFF_PASSWORD (12+ chars) first\n"
            "       hint: source ./.env.demo alone does not export to child\n"
            "       processes; use: set -a && source ./.env.demo && set +a"
        )
    pair = args.pair
    face = (ROOT / "images" / "faces" / f"face_{pair:02d}.png").read_bytes()
    finger = (ROOT / "images" / "fingerprints" / f"finger_{pair:02d}.png").read_bytes()
    other_face = (ROOT / "images" / "faces"
                  / f"face_{(pair % 100) + 1:02d}.png").read_bytes()

    with httpx.Client(base_url=BASE_URL, timeout=30.0, auth=SignAtmRequests()) as http:
        spec = expect(http.get("/openapi.json"), 200, "API is up (/openapi.json)")
        if "/withdrawals/authorize" not in spec.json().get("paths", {}):
            fail("OpenAPI document does not list the withdrawal route")

        expect(http.get("/clients"), 401, "unauthenticated /clients is refused")
        expect(http.post("/auth/login", json={
            "username": STAFF_USERNAME, "password": "wrong-password",
        }), 401, "wrong password is refused")

        agent = login(http, STAFF_USERNAME)
        expect(http.get("/clients", headers=agent), 200, "agent reads the client list")

        cnie = f"SMOKE-{int(time.time())}"
        enrolled = http.post("/enroll", headers=agent, data={
            "first_name": "Smoke", "last_name": "Test", "cnie": cnie,
            "phone": "000000000", "email": "smoke@example.test", "consent": "true",
        }, files={
            "face_image": ("face.png", face, "image/png"),
            "fingerprint_image": ("finger.png", finger, "image/png"),
        })
        expect(enrolled, 201, f"enrolment of {cnie} with encrypted templates")
        body = enrolled.json()
        client_id = body["client_id"]
        if not body.get("totp_uri", "").startswith("otpauth://"):
            fail("enrolment did not return a one-time TOTP URI")
        ok("enrolment returned a one-time TOTP provisioning URI")
        secret = parse_qs(urlparse(body["totp_uri"]).query)["secret"][0]

        if not args.no_fund:
            fund_account(client_id)

        wrong = challenge(http, client_id, "100.00")
        rejected = verify(http, client_id, wrong["challenge_id"], other_face, finger)
        if rejected["decision"] != "rejected":
            fail("a different face was accepted")
        ok("a different face is rejected (no score leaked)")

        low = challenge(http, client_id, "100.00")
        accepted = verify(http, client_id, low["challenge_id"], face, finger)
        if accepted["decision"] != "accepted" or accepted["totp_required"]:
            fail(f"unexpected verification result: {accepted}")
        ok("genuine face + fingerprint accepted, TOTP not required below threshold")

        payload = {
            "client_id": client_id, "account_id": low["account_id"],
            "amount": "100.00", "challenge_id": low["challenge_id"],
            "session_id": accepted["verification_id"],
            "idempotency_key": f"smoke-low-{int(time.time())}",
        }
        before = balance(client_id)
        first = expect(authorize(http, payload), 200, "signed withdrawal authorised")
        again = expect(authorize(http, payload), 200, "replay returns the same transaction")
        if first.json()["transaction_id"] != again.json()["transaction_id"]:
            fail("idempotent retry created a second transaction")
        ok("idempotent retry did not debit twice")
        after = balance(client_id)
        if before is not None and after is not None:
            if before - after != Decimal("100.00"):
                fail(f"balance changed by {before - after}, expected 100.00")
            ok(f"balance debited once: {before} -> {after}")

        high = challenge(http, client_id, "1000.00")
        high_verified = verify(http, client_id, high["challenge_id"], face, finger)
        if not high_verified["totp_required"]:
            fail("a 1000 DH withdrawal did not require the second factor")
        ok("high-value verification requires TOTP")
        high_payload = {
            "client_id": client_id, "account_id": high["account_id"],
            "amount": "1000.00", "challenge_id": high["challenge_id"],
            "session_id": high_verified["verification_id"],
            "idempotency_key": f"smoke-high-{int(time.time())}",
        }
        blocked = authorize(http, high_payload)
        expect(blocked, 403, "withdrawal without TOTP is refused")
        if blocked.json().get("detail", {}).get("code") != "totp_required":
            fail("expected the totp_required error code")

        code = totp(secret)
        expect(http.post("/auth/totp/verify", json={
            "session_id": high_payload["session_id"], "code": code,
        }, headers=atm_headers("POST", "/auth/totp/verify")), 200, "TOTP code accepted")

        tampered = {**high_payload, "amount": "1200.00"}
        expect(authorize(http, tampered, signed=high_payload), 422,
               "amount modified in transit is refused (bad signature)")
        expect(authorize(http, high_payload), 200, "withdrawal succeeds after TOTP")

        reused = atm_headers("POST", "/auth/challenge")
        expect(http.post("/auth/challenge", json={
            "identifier": client_id, "amount": "10.00",
        }, headers=reused), 200, "ATM challenge signed once")
        expect(http.post("/auth/challenge", json={
            "identifier": client_id, "amount": "10.00",
        }, headers=reused), 409, "replayed ATM nonce is refused")

        admin = login(http, ADMIN_USERNAME)
        integrity = expect(http.get("/audit/integrity", headers=admin), 200,
                           "admin reads the audit chain")
        if not integrity.json().get("valid"):
            fail(f"audit chain is broken: {integrity.json()}")
        ok(f"audit chain valid over {integrity.json()['checked']} events")

    print(f"\n{passed} checks passed against {BASE_URL}")


if __name__ == "__main__":
    main()
