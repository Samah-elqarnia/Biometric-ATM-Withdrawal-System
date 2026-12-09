"""Scenario C : retraits et TOTP (sans concurrence)."""
from decimal import Decimal

import pytest

from helpers import code_of

pytestmark = pytest.mark.scenario("C")

INITIAL = Decimal("5000.00")     # DEMO_INITIAL_BALANCE de la pile de test (.env.gen-env.sh)


def test_c01_retrait_sans_totp_sous_le_seuil(stack):
    c = stack.enroll()
    cid, sid, totp_required = stack.accepted_session(c, "500.00")
    assert totp_required is False
    r = stack.authorize(c, "500.00", cid, sid)
    assert r.status_code == 200 and r.json()["status"] == "accepted" and r.json()["amount"] == "500.00"
    assert stack.balance(c) == INITIAL - Decimal("500.00")


def test_c02_retrait_avec_totp_valide(stack):
    c = stack.enroll()
    cid, sid, totp_required = stack.accepted_session(c, "1000.00")
    assert totp_required is True
    refused = stack.authorize(c, "1000.00", cid, sid)
    assert refused.status_code == 403 and code_of(refused) == "totp_required"
    t = stack.totp_verify(sid, stack.totp_code(c))
    assert t.status_code == 200 and t.json() == {"session_id": sid, "verified": True}
    ok = stack.authorize(c, "1000.00", cid, sid)
    assert ok.status_code == 200 and ok.json()["amount"] == "1000.00"
    assert stack.balance(c) == INITIAL - Decimal("1000.00")


def test_c03_totp_incorrect(stack):
    c = stack.enroll()
    cid, sid, _ = stack.accepted_session(c, "1000.00")
    valid = {stack.totp_code(c, k) for k in (-2, -1, 0, 1, 2)}
    wrong = next(f"{n:06d}" for n in range(123456, 999999) if f"{n:06d}" not in valid)
    t = stack.totp_verify(sid, wrong)
    assert t.status_code == 401 and code_of(t) == "authentication_failed"
    assert stack.authorize(c, "1000.00", cid, sid).status_code == 403
    assert stack.balance(c) == INITIAL


def test_c04_totp_expire(stack):
    c = stack.enroll()
    cid, sid, _ = stack.accepted_session(c, "1000.00")
    old = stack.totp_code(c, -10)                    # il y a 10 periodes, hors fenetre de tolerance
    assert old not in {stack.totp_code(c, k) for k in (-1, 0, 1)}
    t = stack.totp_verify(sid, old)
    assert t.status_code == 401
    assert stack.balance(c) == INITIAL


def test_c05_totp_reutilise(stack):
    c = stack.enroll()
    code = stack.totp_code(c)
    cid, sid, _ = stack.accepted_session(c, "1000.00")
    assert stack.totp_verify(sid, code).status_code == 200
    assert stack.authorize(c, "1000.00", cid, sid).status_code == 200
    cid2, sid2, _ = stack.accepted_session(c, "1000.00")      # nouvelle verification, meme client
    replay = stack.totp_verify(sid2, code)
    assert replay.status_code == 409 and code_of(replay) == "replay_detected"
    assert stack.authorize(c, "1000.00", cid2, sid2).status_code == 403
    assert stack.balance(c) == INITIAL - Decimal("1000.00")


def test_c06_totp_ne_remplace_pas_une_biometrie_refusee(stack):
    c = stack.enroll()
    ch = stack.challenge(c, "1000.00").json()["challenge_id"]
    v = stack.verify(c, ch, face=c.impostor_face(), fp=c.impostor_fp())
    assert v.json()["decision"] == "rejected" and v.json()["verification_id"] is None
    code = stack.totp_code(c)
    # Aucune session n'existe : ni l'identifiant de defi ni un identifiant invente ne sont acceptes.
    for fake in (ch, "00000000-0000-0000-0000-000000000000"):
        t = stack.totp_verify(fake, code)
        assert t.status_code == 404 and code_of(t) == "session_not_found"
        a = stack.authorize(c, "1000.00", ch, fake)
        assert a.status_code in (403, 409), a.text
    assert stack.balance(c) == INITIAL and stack.transactions(c) == []


def test_c07_solde_insuffisant(stack):
    c = stack.enroll()
    cid, sid, _ = stack.accepted_session(c, "6000.00")
    assert stack.totp_verify(sid, stack.totp_code(c)).status_code == 200
    r = stack.authorize(c, "6000.00", cid, sid)
    assert r.status_code == 409 and code_of(r) == "insufficient_balance"
    assert stack.balance(c) == INITIAL and stack.transactions(c) == []


def test_c08_plafond_journalier_depasse(stack):
    c = stack.enroll()
    cid, sid, _ = stack.accepted_session(c, "2500.00")
    assert stack.totp_verify(sid, stack.totp_code(c)).status_code == 200
    r = stack.authorize(c, "2500.00", cid, sid)
    assert r.status_code == 409 and code_of(r) == "daily_limit_exceeded"
    assert stack.balance(c) == INITIAL


def test_c09_profil_suspendu(stack):
    c = stack.enroll()
    sup = stack.token("supervisor1")
    # Suspendu avant le defi.
    assert stack.req("POST", f"/api/accounts/{c.account_id}/suspend", sup).status_code == 200
    r = stack.challenge(c, "200.00")
    assert r.status_code in (403, 404) and code_of(r) in ("client_not_found", "account_not_active")
    assert stack.req("POST", f"/api/accounts/{c.account_id}/reactivate", sup).status_code == 200
    # Suspendu entre la verification et l'autorisation.
    cid, sid, _ = stack.accepted_session(c, "200.00")
    assert stack.req("POST", f"/api/accounts/{c.account_id}/suspend", sup).status_code == 200
    a = stack.authorize(c, "200.00", cid, sid)
    assert a.status_code == 403 and code_of(a) == "account_not_active"
    assert stack.balance(c) == INITIAL


def test_c10_profil_revoque(stack):
    c = stack.enroll()
    sup = stack.token("supervisor1")
    cid, sid, _ = stack.accepted_session(c, "200.00")
    assert stack.req("DELETE", f"/api/templates/{c.template_id}", sup).status_code == 200
    a = stack.authorize(c, "200.00", cid, sid)
    assert a.status_code == 403 and code_of(a) == "account_not_active"
    assert stack.challenge(c, "200.00").status_code in (403, 404)
    assert stack.balance(c) == INITIAL


def test_c11_montant_modifie_apres_verification(stack):
    c = stack.enroll()
    cid, sid, _ = stack.accepted_session(c, "500.00")
    for other in ("400.00", "900.00"):
        r = stack.authorize(c, other, cid, sid)
        assert r.status_code == 403 and code_of(r) == "transaction_binding_mismatch"
    assert stack.balance(c) == INITIAL
    # Le defi et la session restent utilisables pour le montant d'origine.
    assert stack.authorize(c, "500.00", cid, sid).status_code == 200


def test_c12_defi_expire(stack):
    c = stack.enroll()
    ch = stack.challenge(c, "200.00").json()["challenge_id"]
    stack.sql(f"update auth_challenges set expires_at = now() - interval '1 minute' where id='{ch}'")
    v = stack.verify(c, ch)
    assert v.status_code == 409 and code_of(v) == "challenge_used_or_expired"
    # Defi valide verifie, puis expire avant l'autorisation.
    cid, sid, _ = stack.accepted_session(c, "200.00")
    stack.sql(f"update auth_challenges set expires_at = now() - interval '1 minute' where id='{cid}'")
    a = stack.authorize(c, "200.00", cid, sid)
    assert a.status_code == 409 and code_of(a) == "challenge_used_or_expired"
    assert stack.balance(c) == INITIAL


def test_c13_defi_reutilise(stack):
    c = stack.enroll()
    cid, sid, _ = stack.accepted_session(c, "200.00")
    again = stack.verify(c, cid)
    assert again.status_code == 409 and code_of(again) == "challenge_used_or_expired"
    assert stack.authorize(c, "200.00", cid, sid).status_code == 200
    second = stack.authorize(c, "200.00", cid, sid)       # autre cle d'idempotence, meme defi
    assert second.status_code == 409 and code_of(second) == "challenge_used_or_expired"
    assert stack.balance(c) == INITIAL - Decimal("200.00")


def test_c14_transaction_repetee_un_seul_debit(stack):
    c = stack.enroll()
    cid, sid, _ = stack.accepted_session(c, "300.00")
    first = stack.authorize(c, "300.00", cid, sid, idem="itest-c14-repeat-key")
    second = stack.authorize(c, "300.00", cid, sid, idem="itest-c14-repeat-key")
    assert first.status_code == second.status_code == 200
    assert first.json()["transaction_id"] == second.json()["transaction_id"]
    assert stack.balance(c) == INITIAL - Decimal("300.00")
    assert len(stack.transactions(c)) == 1
    assert stack.sql(f"select count(*) from transactions where account_id='{c.account_id}'") == "1"


def test_c15_autorisations_concurrentes():
    pytest.skip("NON EXECUTE : hors perimetre de ce passage (priorite du plan de tests : C sans concurrence) ; "
                "serialisation par verrou de ligne PostgreSQL non verifiee ici")
