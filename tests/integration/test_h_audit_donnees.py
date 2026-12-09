"""Scenario H : audit et protection des donnees. Les alterations controlees sont faites sur la
base de la pile de TEST (jetable) et restaurees aussitot ; ce fichier s'execute apres les autres
pour que le balayage des journaux couvre toute la session."""
from decimal import Decimal

import pytest

from helpers import find_event, code_of

pytestmark = pytest.mark.scenario("H")


def _sq(value: str) -> str:
    return value.replace("'", "''")


def test_h01_journalisation_enrolement_acceptation_refus_retrait(stack):
    c = stack.enroll()
    agent_id = stack.req("GET", "/api/auth/me", stack.token("agent1")).json()["user_id"]
    ch = stack.challenge(c, "200.00").json()["challenge_id"]
    ko = stack.verify(c, ch, face=c.impostor_face(), fp=c.impostor_fp())
    assert ko.json()["decision"] == "rejected"
    cid, sid, _ = stack.accepted_session(c, "200.00")
    tx = stack.authorize(c, "200.00", cid, sid).json()["transaction_id"]
    events = stack.events(200)
    enrolled = find_event(events, "enrollment_created", subject=c.client_id)
    assert enrolled and enrolled["actor_id"] == agent_id
    assert find_event(events, "challenge_issued", subject=c.client_id, detail_prefix=ch)
    assert find_event(events, "verification_rejected", subject=c.client_id, detail_prefix=ch)
    accepted = find_event(events, "verification_accepted", subject=c.client_id)
    assert accepted and accepted["detail"] == sid
    executed = find_event(events, "withdrawal_executed", subject=c.client_id)
    assert executed and executed["detail"] == tx
    for event in events:     # ni score, ni montant dans les details d'evenements
        assert "score" not in event["detail"].lower()


def test_h02_journalisation_suspension_reactivation_revocation(stack):
    c = stack.enroll()
    sup = stack.token("supervisor1")
    sup_id = stack.req("GET", "/api/auth/me", sup).json()["user_id"]
    assert stack.req("POST", f"/api/accounts/{c.account_id}/suspend", sup).status_code == 200
    assert stack.req("POST", f"/api/accounts/{c.account_id}/reactivate", sup).status_code == 200
    assert stack.req("DELETE", f"/api/templates/{c.template_id}", sup).status_code == 200
    events = stack.events(200)
    suspended = find_event(events, "client_suspended", subject=c.client_id)
    assert suspended and suspended["actor_id"] == sup_id
    assert find_event(events, "client_active", subject=c.client_id)
    revoked = find_event(events, "template_revoked", subject=c.client_id)
    assert revoked and revoked["detail"] == c.template_id


def test_h03_refus_journalise_malgre_le_rollback_metier(stack):
    c = stack.enroll()
    cid, sid, _ = stack.accepted_session(c, "6000.00")
    assert stack.totp_verify(sid, stack.totp_code(c)).status_code == 200
    refused = stack.authorize(c, "6000.00", cid, sid)
    assert refused.status_code == 409 and code_of(refused) == "insufficient_balance"
    assert stack.balance(c) == Decimal("5000.00") and stack.transactions(c) == []   # rollback metier
    event = find_event(stack.events(200), "withdrawal_refused", subject=c.client_id)
    assert event and event["detail"].startswith("withdrawal:insufficient_balance:" + cid)
    assert stack.sql(f"select status from auth_challenges where id='{cid}'") == "verified"  # defi non consomme


def test_h04_integrite_du_journal(stack):
    report = stack.integrity()
    assert report["valid"] is True and report["checked"] > 50 and report["broken_event_id"] is None


def test_h05_alteration_controlee_du_journal_detectee(stack):
    total = int(stack.sql("select max(sequence) from audit_events"))
    target = total - 3
    row = stack.sql(f"select id, detail from audit_events where sequence={target}")
    event_id, _, original = row.partition("|")
    try:
        stack.sql(f"update audit_events set detail = detail || 'x' where sequence={target}")
        report = stack.integrity()
        assert report["valid"] is False and report["broken_event_id"] == event_id
    finally:
        stack.sql(f"update audit_events set detail = '{_sq(original)}' where sequence={target}")
    assert stack.integrity()["valid"] is True            # restauration verifiee


def test_h06_alteration_controlee_d_un_gabarit_chiffre_detectee(stack):
    c = stack.enroll()
    original = stack.sql(f"select encode(face_template,'hex') from biometric_templates where id='{c.template_id}'")
    try:
        stack.sql(f"update biometric_templates set face_template = set_byte(face_template, 0, "
                  f"get_byte(face_template, 0) # 255) where id='{c.template_id}'")
        ch = stack.challenge(c, "100.00").json()["challenge_id"]
        v = stack.verify(c, ch)
        assert v.status_code == 422 and code_of(v) == "TEMPLATE_INTEGRITY"
        assert "decision" not in v.text
    finally:
        stack.sql(f"update biometric_templates set face_template = decode('{original}','hex') "
                  f"where id='{c.template_id}'")
    # Erreur serveur : elle ne compte pas contre le client, et l'original restaure fonctionne.
    cid, sid, _ = stack.accepted_session(c, "100.00")
    assert stack.authorize(c, "100.00", cid, sid).status_code == 200


def test_h07_pas_de_donnees_brutes_ni_secrets_dans_les_journaux(stack):
    needles = dict(stack.secret_values)
    for i, value in enumerate(dict.fromkeys(stack.runtime_secrets)):
        needles[f"valeur_de_test_{i}"] = value          # jetons, secrets TOTP, CNIE crees par les tests
    needles = {k: v for k, v in needles.items() if len(v) >= 8}
    n_needles = len(needles)          # comparaisons sur des entiers : jamais de valeur dans un message
    assert n_needles >= 12 and n_needles >= len(stack.secret_values), "balayage trop pauvre"
    patterns = {"jeton JWT (en-tete HS256)": "eyJhbGci", "URI TOTP": "otpauth://",
                "image PNG brute": "IHDR", "mot de passe en clair": "password=", "e-mail de test": "fake@example.test"}
    leaks = []
    scanned = 0
    for service in ("backend", "nginx", "atm-signer", "db"):
        text = stack.logs(service)
        scanned += len(text)
        for name, value in needles.items():
            if value in text:
                leaks.append(f"{service}: {name}")
        for name, value in patterns.items():
            if value in text:
                leaks.append(f"{service}: {name}")
    assert scanned > 1000
    assert "/api/auth/login" in stack.logs("nginx")      # temoin positif : le balayage lit de vrais journaux
    assert leaks == [], leaks            # seuls les NOMS des motifs trouves sont affiches


def test_h08_aucun_secret_dans_les_evenements_d_audit(stack):
    events = stack.events(200)
    blob = "\n".join(f"{e['detail']} {e['actor_id']} {e['subject_id']} {e['event_type']}" for e in events)
    for value in dict.fromkeys(stack.runtime_secrets):
        assert value not in blob
    assert "otpauth" not in blob
