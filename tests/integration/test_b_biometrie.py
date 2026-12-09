"""Scenario B : biometrie (integration, donnees SYNTHETIQUES ; ne mesure pas la precision reelle)."""
import pytest

from helpers import SCORE_WORDS, capture, code_of, flat_png

pytestmark = pytest.mark.scenario("B")


def _challenge(stack, c, amount="200.00"):
    r = stack.challenge(c, amount)
    assert r.status_code == 200, r.text
    return r.json()["challenge_id"]


def test_b01_visage_et_empreinte_corrects_acceptes(stack):
    c = stack.enroll()
    v = stack.verify(c, _challenge(stack, c))
    assert v.status_code == 200
    assert v.json()["decision"] == "accepted" and v.json()["verification_id"]
    assert v.json()["totp_required"] is False


def test_b02_visage_incorrect_refuse(stack):
    c = stack.enroll()
    v = stack.verify(c, _challenge(stack, c), face=c.impostor_face(), fp=c.probe_images()[1])
    assert v.status_code == 200 and v.json()["decision"] == "rejected"
    assert v.json()["verification_id"] is None and v.json()["totp_required"] is False


def test_b03_empreinte_incorrecte_refusee(stack):
    c = stack.enroll()
    v = stack.verify(c, _challenge(stack, c), face=c.probe_images()[0], fp=c.impostor_fp())
    assert v.status_code == 200 and v.json()["decision"] == "rejected"
    assert v.json()["verification_id"] is None


def test_b04_deux_modalites_incorrectes_refusees(stack):
    c = stack.enroll()
    v = stack.verify(c, _challenge(stack, c), face=c.impostor_face(), fp=c.impostor_fp())
    assert v.status_code == 200 and v.json()["decision"] == "rejected"


def test_b05_mauvaise_qualite_erreur_appropriee(stack):
    c = stack.enroll()
    good_face, good_fp = c.probe_images()
    low = stack.verify(c, _challenge(stack, c), face=flat_png(), fp=good_fp)
    assert low.status_code == 422 and code_of(low) == "LOW_IMAGE_QUALITY"
    junk = stack.verify(c, _challenge(stack, c), face=good_face, fp=b"pas une image")
    assert junk.status_code == 422 and code_of(junk) == "INVALID_IMAGE"


def test_b06_echecs_repetes_blocage_et_orientation_agence(stack):
    c = stack.enroll()
    for n in range(3):
        v = stack.verify(c, _challenge(stack, c), face=c.impostor_face(), fp=c.impostor_fp())
        assert v.json()["decision"] == "rejected", f"refus {n + 1}/3"
    blocked = stack.challenge(c, "200.00")
    assert blocked.status_code == 429 and code_of(blocked) == "fallback_required"
    assert int(blocked.headers["Retry-After"]) > 0
    # Meme les bonnes captures ne passent pas : aucun nouveau defi.
    again = stack.challenge(c, "200.00")
    assert again.status_code == 429


def test_b07_aucun_score_dans_les_reponses(stack):
    c = stack.enroll()
    ok = stack.verify(c, _challenge(stack, c))
    ko = stack.verify(c, _challenge(stack, c), face=c.impostor_face(), fp=c.impostor_fp())
    for r in (ok, ko):
        assert set(r.json()) == {"verification_id", "decision", "totp_required"}
        assert not SCORE_WORDS.search(r.text)
        assert not any(SCORE_WORDS.search(k) or SCORE_WORDS.search(v) for k, v in r.headers.items())
