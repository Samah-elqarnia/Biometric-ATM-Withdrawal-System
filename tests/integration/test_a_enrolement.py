"""Scenario A : enrolement (complement de B a H, cas simples)."""
import pytest

from helpers import SCORE_WORDS, capture, code_of, flat_png

pytestmark = pytest.mark.scenario("A")


def test_a01_enrolement_reussi_profil_actif_totp_une_fois(stack):
    identity = stack.next_identity()
    cnie = "ITEST-A01"
    r = stack.enroll_raw(cnie + "-" + str(identity), capture(identity, 1000, "face"),
                         capture(identity, 1000, "fingerprint"))
    assert r.status_code == 201
    body = r.json()
    assert set(body) == {"status", "message", "client_id", "totp_uri"}
    assert body["totp_uri"].startswith("otpauth://totp/")
    assert body["client_id"] in body["totp_uri"] and "ITEST-A01" not in body["totp_uri"]
    detail = stack.req("GET", f"/api/clients/{body['client_id']}", stack.token("agent1")).json()
    assert detail["status"] == "active" and detail["template_status"] == "active"
    # Le TOTP n'est jamais relivre : aucune route ne le redonne.
    assert "totp" not in str(detail).lower()


def test_a02_client_existant_409(stack):
    c = stack.enroll()
    r = stack.enroll_raw(c.cnie, *c.enroll_images())
    assert r.status_code == 409 and code_of(r) == "cnie_already_enrolled"


def test_a03_consentement_absent(stack):
    face, fp = capture(3999, 1, "face"), capture(3999, 1, "fingerprint")
    refused = stack.enroll_raw("ITEST-A03-NO", face, fp, consent="false")
    assert refused.status_code == 422 and code_of(refused) == "consent_required"
    missing = stack.req("POST", "/api/enroll", stack.token("agent1"),
                        data={"first_name": "T", "last_name": "I", "cnie": "ITEST-A03-M",
                              "phone": "0", "email": "fake@example.test"},
                        files={"face_image": ("f.png", face, "image/png"),
                               "fingerprint_image": ("p.png", fp, "image/png")})
    assert missing.status_code == 422


def test_a04_image_invalide_et_qualite(stack):
    good = capture(3998, 1, "fingerprint")
    bad = stack.enroll_raw("ITEST-A04-X", b"ceci n'est pas une image", good)
    assert bad.status_code == 422 and code_of(bad) == "INVALID_IMAGE"
    low = stack.enroll_raw("ITEST-A04-Y", flat_png(), good)
    assert low.status_code == 422 and code_of(low) == "LOW_IMAGE_QUALITY"
    # Rien n'a ete cree pour ces CNIE.
    assert stack.sql("select count(*) from clients where cnie like 'ITEST-A04-%'") == "0"


def test_a05_modalite_manquante(stack):
    r = stack.enroll_raw("ITEST-A05", capture(3997, 1, "face"), b"", omit=("fingerprint_image",))
    assert r.status_code == 422 and code_of(r) == "validation_error"


def test_a06_gabarits_chiffres_pas_d_image_brute_en_base(stack):
    c = stack.enroll()
    row = stack.sql(f"select encode(substr(face_template,1,4),'hex'), "
                    f"encode(substr(fingerprint_template,1,4),'hex'), length(face_nonce) "
                    f"from biometric_templates where id='{c.template_id}'")
    face_head, fp_head, nonce_len = row.split("|")
    assert face_head != "89504e47" and fp_head != "89504e47"      # pas d'en-tete PNG
    assert nonce_len == "12"                                       # AES-GCM : nonce present
    # Controle limite : l'en-tete PNG est absent des gabarits ; ne prouve pas l'absence de
    # copie ailleurs (aucun volume d'images n'existe dans la pile Compose).
