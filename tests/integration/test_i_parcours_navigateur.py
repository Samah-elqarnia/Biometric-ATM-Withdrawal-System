"""Scenario I : parcours navigateur. NON EXECUTES : voir tests/integration/parcours_navigateur.md."""
import pytest

pytestmark = pytest.mark.scenario("I")

REASON = ("NON EXECUTE : aucun outil de pilotage de navigateur (Playwright, Selenium, Puppeteer) "
          "n'est installe dans l'environnement et aucune dependance non epinglee ne doit etre ajoutee ; "
          "procedure manuelle dans tests/integration/parcours_navigateur.md")


@pytest.mark.parametrize("parcours", [
    "I1 retrait nominal accepte (/agency/ puis /atm/)",
    "I2 biometrie refusee puis orientation vers l'agence (/atm/)",
    "I3 secours avec approbation du superviseur (/agency/)",
])
def test_i_parcours(parcours):
    pytest.skip(f"{REASON} [{parcours}]")


@pytest.mark.parametrize("element", [
    "retrait avec TOTP (navigateur)", "consultation de l'audit (navigateur)",
    "verification de l'integrite du journal (navigateur)", "expiration de session et logout (navigateur)",
])
def test_i_autres_parcours(element):
    pytest.skip(f"NON EXECUTE : hors des trois parcours prioritaires du plan de tests et sans outil de pilotage [{element}]")
