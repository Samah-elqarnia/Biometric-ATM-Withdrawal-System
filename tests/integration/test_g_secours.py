"""Scenario G : secours non biometrique (approbation du superviseur)."""
from decimal import Decimal

import pytest

from helpers import code_of, find_event

pytestmark = pytest.mark.scenario("G")
INITIAL = Decimal("5000.00")


def _prepare(stack, amount="300.00", idem="itest-g-key-0001", **kw):
    c = stack.enroll()
    body = stack.approval_body(c, amount, f"{idem}-{c.client_id[:8]}", **kw)
    return c, body


def test_g01_secours_apres_approbation(stack):
    c, body = _prepare(stack)
    approval = stack.approval_token(body)
    assert approval.status_code == 200
    token = approval.json()["approval_token"]
    stack.runtime_secrets.append(token)
    r = stack.alternative(body, token)
    assert r.status_code == 200 and r.json()["status"] == "accepted" and r.json()["amount"] == "300.00"
    assert stack.balance(c) == INITIAL - Decimal("300.00")
    tx = stack.transactions(c)
    assert len(tx) == 1 and tx[0]["type"] == "alternative" and tx[0]["atm_id"] is None
    # Le superviseur ne se connecte pas lui-meme : aucun identifiant n'est transmis a l'agent.
    assert set(approval.json()) == {"approval_token", "operation_digest", "expires_in"}


def test_g02_refus_sans_approbation(stack):
    c, body = _prepare(stack)
    r = stack.alternative(body, None)
    assert r.status_code == 401 and code_of(r) == "authentication_failed"
    r = stack.alternative(body, "pas-un-jeton")
    assert r.status_code == 401
    # Un jeton d'acces du superviseur n'est pas un jeton d'approbation.
    r = stack.alternative(body, stack.token("supervisor1"))
    assert r.status_code == 401
    assert stack.balance(c) == INITIAL and stack.transactions(c) == []


def test_g03_roles_non_autorises(stack):
    c, body = _prepare(stack)
    token = stack.approval_token(body).json()["approval_token"]
    for user in ("supervisor1", "auditor1", "admin1"):
        r = stack.alternative(body, token, agent=user)
        assert r.status_code == 403 and code_of(r) == "authorization_failed", user
    for user in ("agent1", "auditor1", "admin1"):
        r = stack.approval_token(body, supervisor=user)
        assert r.status_code == 403 and code_of(r) == "authorization_failed", user
    assert stack.balance(c) == INITIAL


def test_g04_approbation_liee_a_l_operation(stack):
    c, body = _prepare(stack)
    token = stack.approval_token(body).json()["approval_token"]
    for change in ({"amount": "301.00"}, {"idempotency_key": "itest-g04-autre-cle"},
                   {"cnie_checked": False}):
        r = stack.alternative(dict(body, **change), token)
        assert r.status_code == 403, change
    other = stack.enroll()
    r = stack.alternative(dict(body, client_id=other.client_id, account_id=other.account_id), token)
    assert r.status_code == 403
    assert stack.balance(c) == INITIAL and stack.balance(other) == INITIAL
    # CNIE non verifiee : meme avec une approbation correspondante, refus.
    nocnie = dict(body, cnie_checked=False)
    token2 = stack.approval_token(nocnie).json()["approval_token"]
    r = stack.alternative(nocnie, token2)
    assert r.status_code == 403 and code_of(r) == "supervisor_approval_required"


def test_g05_controle_du_solde_et_du_plafond(stack):
    c, body = _prepare(stack, "6000.00")
    r = stack.alternative(body, stack.approval_token(body).json()["approval_token"])
    assert r.status_code == 409 and code_of(r) == "insufficient_balance"
    c2, body2 = _prepare(stack, "2500.00")
    r = stack.alternative(body2, stack.approval_token(body2).json()["approval_token"])
    assert r.status_code == 409 and code_of(r) == "daily_limit_exceeded"
    assert stack.balance(c) == INITIAL and stack.balance(c2) == INITIAL
    assert stack.transactions(c) == [] and stack.transactions(c2) == []


def test_g06_absence_de_double_debit(stack):
    c, body = _prepare(stack)
    token = stack.approval_token(body).json()["approval_token"]
    first = stack.alternative(body, token)
    # E3-6 : le meme jeton d'approbation ne sert qu'une fois.
    replay = stack.alternative(body, token)
    assert replay.status_code == 403 and code_of(replay) == "approval_reused"
    # La cle d'idempotence protege toujours contre un double debit : un NOUVEAU
    # jeton rejoue la meme operation et rend la meme transaction.
    second = stack.alternative(body, stack.approval_token(body).json()["approval_token"])
    assert first.status_code == second.status_code == 200
    assert first.json()["transaction_id"] == second.json()["transaction_id"]
    assert stack.balance(c) == INITIAL - Decimal("300.00")
    assert len(stack.transactions(c)) == 1
    # Meme cle, autre montant : refus, pas de nouveau debit.
    other = dict(body, amount="100.00")
    r = stack.alternative(other, stack.approval_token(other).json()["approval_token"])
    assert r.status_code == 409 and code_of(r) == "idempotency_key_reused"
    assert stack.balance(c) == INITIAL - Decimal("300.00")


def test_g07_journalisation_specifique(stack):
    c, body = _prepare(stack)
    stack.approval_token(body)
    token = stack.approval_token(body).json()["approval_token"]
    assert stack.alternative(body, token).status_code == 200
    bad_c, bad_body = _prepare(stack, "6000.00")
    stack.alternative(bad_body, stack.approval_token(bad_body).json()["approval_token"])
    events = stack.events(200)
    assert find_event(events, "supervisor_approval_issued", subject=c.client_id)
    assert find_event(events, "supervisor_approval_used", subject=c.client_id)
    executed = find_event(events, "withdrawal_alternative", subject=c.client_id)
    assert executed
    assert find_event(events, "withdrawal_executed", subject=c.client_id) is None   # pas confondu avec un retrait DAB
    refused = find_event(events, "withdrawal_refused", subject=bad_c.client_id,
                         detail_prefix="alternative:insufficient_balance:")
    assert refused
