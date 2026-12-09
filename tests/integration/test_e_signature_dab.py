"""Scenario E : signature DAB (nginx -> signer -> backend ; requetes forgees dans le conteneur)."""
import json
import re

import pytest

from helpers import code_of

pytestmark = pytest.mark.scenario("E")

UNKNOWN_CLIENT = {"identifier": "itest-client-inexistant", "amount": "1.00"}
CHALLENGE = "/auth/challenge"


def probe(stack, path=CHALLENGE, body=None, **kw):
    r = stack.atm_direct(path, body=json.dumps(body if body is not None else UNKNOWN_CLIENT), **kw)
    return r if len(r) > 1 else r[0]


def test_e01_signature_valide_via_nginx_et_signer(stack):
    c = stack.enroll()
    r = stack.challenge(c, "100.00")          # le signer signe le chemin vu par FastAPI (/auth/challenge)
    assert r.status_code == 200 and set(r.json()) >= {"challenge_id", "nonce", "account_id"}


def test_e02_signature_valide_directe_authentifiee(stack):
    r = probe(stack)
    # Authentifie : on atteint la logique metier (client inconnu), pas un 401.
    assert r["status"] == 404 and "client_not_found" in r["body"]


def test_e03_signature_invalide(stack):
    r = probe(stack, sig="invalid")
    assert r["status"] == 401 and "authentication_failed" in r["body"]


def test_e04_signature_absente(stack):
    r = probe(stack, sig="absent")
    assert r["status"] == 401


def test_e05_nonce_reutilise(stack):
    first, second = probe(stack, repeat=2)
    assert first["status"] == 404                       # premier usage : authentifie
    assert second["status"] == 409 and "replay_detected" in second["body"]


def test_e06_timestamp_expire(stack):
    for offset in (-3600, 3600):
        r = probe(stack, ts_offset=offset)
        assert r["status"] == 401, offset


def test_e07_corps_modifie_apres_signature_transaction(stack):
    signed = {"client_id": "c", "account_id": "a", "amount": "100.00", "session_id": "s",
              "challenge_id": "h", "idempotency_key": "itest-e07-key"}
    path = "/withdrawals/authorize"
    # Signature de transaction calculee pour 100.00, corps envoye avec 900.00.
    body = dict(signed, amount="900.00")
    tampered = probe(stack, path, body, tx_sign=signed)
    assert tampered["status"] == 422 and "integrity_failure" in tampered["body"]
    missing = probe(stack, path, body)
    assert missing["status"] == 401
    # Signature et corps coherents : la verification passe (compte fictif inconnu -> 404 metier).
    consistent = probe(stack, path, signed, tx_sign=signed)
    assert consistent["status"] == 404 and "account_not_found" in consistent["body"]
    # Observation documentee (pas une exigence) : la signature des en-tetes ATM couvre
    # identifiant, horodatage, nonce, methode et chemin, pas le corps (security/authentication/atm_auth.py) ;
    # c'est X-Transaction-Signature qui protege le corps du retrait.


def test_e08_route_non_autorisee_par_le_signer(stack):
    for path in ("/api/atm/clients", "/api/atm/auth/login", "/api/atm/audit/events",
                 "/api/atm/withdrawals/alternative", "/api/atm/auth/approval", "/api/atm/enroll"):
        r = stack.req("POST", path, json={})
        assert r.status_code == 404 and code_of(r) == "not_found", path
    r = stack.req("GET", "/api/atm/auth/challenge")
    assert r.status_code == 405
    r = stack.req("POST", "/api/atm/auth/challenge?x=1", json=UNKNOWN_CLIENT)
    assert r.status_code == 400


def test_e09_en_tetes_dab_injectes_ignores(stack):
    c = stack.enroll()
    forged = {"X-ATM-ID": "00000000-0000-0000-0000-000000000000", "X-ATM-Timestamp": "1",
              "X-ATM-Nonce": "n" * 24, "X-ATM-Signature": "0" * 64,
              "X-Transaction-Signature": "0" * 64}
    r = stack.req("POST", "/api/atm/auth/challenge", headers=forged,
                  json={"identifier": c.client_id, "amount": "100.00"})
    assert r.status_code == 200              # le signer ecrase les en-tetes forges par les siens
    # Retrait : la signature de transaction forgee est remplacee, pas transmise.
    cid, sid, _ = stack.accepted_session(c, "100.00")
    a = stack.req("POST", "/api/atm/withdrawals/authorize", headers=forged, json={
        "client_id": c.client_id, "account_id": c.account_id, "amount": "100.00",
        "challenge_id": cid, "session_id": sid, "idempotency_key": "itest-e09-key-1"})
    assert a.status_code == 200
    # Meme refus via un en-tete portant l'identifiant d'un DAB sur une route du personnel.
    r = stack.req("GET", "/api/auth/me", headers=forged)
    assert r.status_code == 401


def test_e10_absence_du_secret_dans_les_bundles(stack):
    secret_values = [stack.env["ATM_SECRET"], stack.env["JWT_SECRET"], stack.env["AUDIT_HMAC_KEY"],
                     stack.env["SEED_STAFF_PASSWORD"], stack.env["POSTGRES_PASSWORD"]]
    bodies = []
    for app in ("agency", "atm"):
        index = stack.req("GET", f"/{app}/")
        assert index.status_code == 200
        bodies.append(index.text)
        assets = set(re.findall(r'(?:src|href)="(/' + app + r'/[^"]+\.(?:js|css|svg))"', index.text))
        assert assets, f"aucun fichier statique reference par /{app}/"
        for asset in assets:
            r = stack.req("GET", asset)
            assert r.status_code == 200, asset
            bodies.append(r.text)
    blob = "\n".join(bodies)
    for value in secret_values:
        assert value not in blob
    assert "ATM_SECRET" not in blob and "X-ATM-Signature" not in blob


def test_e11_pas_de_contournement_du_signer_via_nginx(stack):
    for path in ("/api/auth/challenge", "/api/verify", "/api/auth/totp/verify",
                 "/api/withdrawals/authorize"):
        r = stack.req("POST", path, json=UNKNOWN_CLIENT)
        assert r.status_code == 403 and code_of(r) == "forbidden", path
    for path in ("/api//auth/challenge", "/api/atm/../auth/challenge", "/api/%61uth/challenge",
                 "/api/auth/challenge/", "/api/atm/%2e%2e/auth/challenge", "/docs", "/openapi.json"):
        r = stack.req("POST", path, json=UNKNOWN_CLIENT)
        assert r.status_code in (400, 403, 404), (path, r.status_code)
        assert code_of(r) != "client_not_found", path       # n'atteint jamais la logique du backend
