"""Scenario F : cycle de vie (suspension, reactivation, mise a jour, revocation)."""
import pytest

from helpers import capture, code_of

pytestmark = pytest.mark.scenario("F")


def _put_template(stack, c, face, fp, token=None):
    return stack.req("PUT", f"/api/templates/{c.template_id}", token or stack.token("supervisor1"),
                     files={"face_image": ("f.png", face, "image/png"),
                            "fingerprint_image": ("p.png", fp, "image/png")})


def test_f01_suspension_refus_puis_reactivation(stack):
    c = stack.enroll()
    sup = stack.token("supervisor1")
    cid = stack.challenge(c, "100.00").json()["challenge_id"]       # defi emis avant la suspension
    s = stack.req("POST", f"/api/accounts/{c.account_id}/suspend", sup)
    assert s.status_code == 200 and s.json() == {"status": "suspended"}
    assert stack.client_detail(c)["status"] == "suspended"
    assert stack.challenge(c, "100.00").status_code in (403, 404)
    v = stack.verify(c, cid)
    assert v.status_code == 403 and code_of(v) == "account_not_active"
    r = stack.req("POST", f"/api/accounts/{c.account_id}/reactivate", sup)
    assert r.status_code == 200 and r.json() == {"status": "active"}
    cid2, sid2, _ = stack.accepted_session(c, "100.00")
    assert stack.authorize(c, "100.00", cid2, sid2).status_code == 200


def test_f02_mise_a_jour_des_references(stack):
    c = stack.enroll()
    new_id = c.identity + 9000
    new_face, new_fp = capture(new_id, 1000, "face"), capture(new_id, 1000, "fingerprint")
    old_face, old_fp = c.probe_images()
    assert _put_template(stack, c, new_face, new_fp, stack.token("agent1")).status_code == 403
    r = _put_template(stack, c, new_face, new_fp)
    assert r.status_code == 200 and r.json() == {"status": "updated"}
    # Les anciennes references ne valent plus ; les nouvelles oui.
    old = stack.verify(c, stack.challenge(c, "100.00").json()["challenge_id"], old_face, old_fp)
    assert old.json()["decision"] == "rejected"
    new = stack.verify(c, stack.challenge(c, "100.00").json()["challenge_id"],
                       capture(new_id, 1001, "face"), capture(new_id, 1001, "fingerprint"))
    assert new.json()["decision"] == "accepted"


def test_f03_revocation_gabarits_effaces_et_refus(stack):
    c = stack.enroll()
    sup = stack.token("supervisor1")
    r = stack.req("DELETE", f"/api/templates/{c.template_id}", sup)
    assert r.status_code == 200 and r.json() == {"status": "revoked"}
    detail = stack.client_detail(c)
    assert detail["status"] == "revoked" and detail["template_status"] == "revoked"
    assert stack.sql(f"select length(face_template), length(fingerprint_template) "
                     f"from biometric_templates where id='{c.template_id}'") == "0|0"
    # Anciens gabarits revoques : aucun defi, meme avec les bonnes captures.
    assert stack.challenge(c, "100.00").status_code in (403, 404)
    # Reactivation impossible, ni mise a jour.
    re_ = stack.req("POST", f"/api/accounts/{c.account_id}/reactivate", sup)
    assert re_.status_code == 409 and code_of(re_) == "client_revoked"
    assert _put_template(stack, c, *c.enroll_images()).status_code == 404
    again = stack.req("DELETE", f"/api/templates/{c.template_id}", sup)
    assert again.status_code == 404


def test_f04_suppression_de_client(stack):
    c = stack.enroll()
    sup = stack.token("supervisor1")
    # Droits : ni l'agent ni l'auditeur ne suppriment.
    assert stack.req("DELETE", f"/api/clients/{c.client_id}", stack.token("agent1")).status_code == 403
    assert stack.req("DELETE", f"/api/clients/{c.client_id}", stack.token("auditor1")).status_code == 403
    r = stack.req("DELETE", f"/api/clients/{c.client_id}", sup)
    assert r.status_code == 200 and r.json() == {"status": "deleted"}
    # Identite anonymisee, statut deleted ; la ligne reste pour l'integrite du journal.
    detail = stack.client_detail(c)
    assert detail["status"] == "deleted" and detail["template_id"] is None
    assert "Integration" not in str(detail) and c.cnie not in str(detail)
    cid = c.client_id
    assert stack.sql(f"select count(*) from subject_links where client_id='{cid}'") == "0"
    assert stack.sql(f"select count(*) from totp_secrets where client_id='{cid}'") == "0"
    # Idempotent : meme reponse, un seul evenement client_deleted, sans donnee personnelle.
    again = stack.req("DELETE", f"/api/clients/{c.client_id}", sup)
    assert again.status_code == 200 and again.json() == {"status": "deleted"}
    assert stack.sql(f"select count(*) from audit_events where event_type='client_deleted' "
                     f"and subject_id='{cid}'") == "1"
    assert stack.sql(f"select count(*) from audit_events where subject_id='{cid}' "
                     f"and (detail ilike '%Integration%' or detail like '%ITEST-%')") == "0"
    # Plus de defi, plus de reactivation.
    assert stack.challenge(c, "100.00").status_code == 404
    re_ = stack.req("POST", f"/api/accounts/{c.account_id}/reactivate", sup)
    assert re_.status_code == 409
    assert stack.req("DELETE", "/api/clients/inconnu", sup).status_code == 404
