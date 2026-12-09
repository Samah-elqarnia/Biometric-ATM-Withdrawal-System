"""Fixtures et rapport « scenario -> reussi / echoue / non execute » (LOT 5)."""
from __future__ import annotations

import pytest

from helpers import Stack

SCENARIO_TITLES = {
    "A": "Enrolement", "B": "Biometrie", "C": "Retraits et TOTP",
    "D": "Authentification et RBAC", "E": "Signature DAB", "F": "Cycle de vie",
    "G": "Secours non biometrique", "H": "Audit et protection des donnees",
    "I": "Parcours navigateur",
}
_scenario_of: dict[str, str] = {}
_outcome: dict[str, tuple[str, str]] = {}   # nodeid -> (statut, raison)
_RANK = {"passed": 0, "skipped": 1, "xfail": 2, "failed": 3}


@pytest.fixture(scope="session")
def stack() -> Stack:
    return Stack()


@pytest.fixture(scope="session", autouse=True)
def _stack_ready(stack: Stack) -> None:
    """La pile doit repondre en HTTPS avec le certificat de TEST ; sinon tout echoue (rc != 0)."""
    response = stack.req("GET", "/healthz", timeout=15)
    assert response.status_code == 200, "pile Compose indisponible sur " + stack.base


def pytest_configure(config):
    config.addinivalue_line("markers", "scenario(letter): scenario du LOT 5 (A a I)")


def pytest_collection_modifyitems(items):
    for item in items:
        marker = item.get_closest_marker("scenario")
        _scenario_of[item.nodeid] = marker.args[0] if marker else "?"


def _record(nodeid: str, status: str, reason: str = "") -> None:
    old = _outcome.get(nodeid)
    if old is None or _RANK[status] >= _RANK[old[0]]:
        _outcome[nodeid] = (status, reason)


def pytest_runtest_logreport(report):
    xfailed = hasattr(report, "wasxfail")
    if report.failed:
        _record(report.nodeid, "failed", "erreur ou assertion (voir le detail ci-dessus)")
    elif report.skipped and xfailed:
        _record(report.nodeid, "xfail", report.wasxfail)
    elif report.skipped:
        reason = report.longrepr[2] if isinstance(report.longrepr, tuple) else str(report.longrepr)
        _record(report.nodeid, "skipped", reason.replace("Skipped: ", ""))
    elif report.when == "call" and report.passed:
        _record(report.nodeid, "passed")


def pytest_terminal_summary(terminalreporter):
    tr = terminalreporter
    rows: dict[str, dict[str, int]] = {}
    for nodeid, (status, _) in _outcome.items():
        letter = _scenario_of.get(nodeid, "?")
        rows.setdefault(letter, {"passed": 0, "failed": 0, "skipped": 0, "xfail": 0})[status] += 1
    tr.section("Tableau des scenarios (LOT 5)")
    tr.write_line(f"{'Scenario':<38}{'reussis':>8}{'echoues':>9}{'non exec.':>10}{'xfail':>7}  statut")
    for letter in sorted(rows):
        r = rows[letter]
        if r["failed"]:
            status = "ECHOUE"
        elif r["passed"] == 0:
            status = "NON EXECUTE"
        else:
            status = "reussi"
            if r["skipped"]:
                status += " (partiel : elements non executes)"
            if r["xfail"]:
                status += " (defaut connu documente)"
        title = f"{letter}. {SCENARIO_TITLES.get(letter, '?')}"
        tr.write_line(f"{title:<38}{r['passed']:>8}{r['failed']:>9}{r['skipped']:>10}{r['xfail']:>7}  {status}")
    notable = [(n, s, why) for n, (s, why) in sorted(_outcome.items()) if s in ("skipped", "xfail", "failed")]
    if notable:
        tr.section("Elements non reussis : detail")
        for nodeid, status, why in notable:
            label = {"skipped": "NON EXECUTE", "xfail": "ECHEC CONNU", "failed": "ECHOUE"}[status]
            tr.write_line(f"[{label}] {nodeid.split('::', 1)[-1]} : {why}")
