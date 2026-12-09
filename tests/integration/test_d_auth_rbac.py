"""Scenario D : authentification et RBAC (via nginx, backend reel)."""
import secrets

import pytest

from helpers import capture, code_of

pytestmark = pytest.mark.scenario("D")

ROLES = {"agent1": "agent", "supervisor1": "supervisor", "auditor1": "auditor", "admin1": "admin"}


@pytest.mark.parametrize("user,role", ROLES.items())
def test_d01_connexion_valide(stack, user, role):
    r = stack.login(user)
    assert r.status_code == 200
    body = r.json()
    assert body["role"] == role and body["token_type"] == "bearer" and body["expires_in"] == 900
    stack.runtime_secrets.append(body["access_token"])
    me = stack.req("GET", "/api/auth/me", body["access_token"])
    assert me.status_code == 200 and me.json()["role"] == role and me.json()["username"] == user
    assert set(me.json()) == {"user_id", "username", "role", "expires_at"}


def test_d02_connexion_invalide(stack):
    r = stack.login("agent1", "mauvais-mot-de-passe-de-test")
    assert r.status_code == 401 and code_of(r) == "authentication_failed"
    assert "access_token" not in r.text
    r = stack.login(f"inconnu-{secrets.token_hex(4)}", "x" * 12)
    assert r.status_code == 401 and code_of(r) == "authentication_failed"


def test_d03_limitation_du_login(stack):
    user = f"limite-{secrets.token_hex(4)}"            # compte inexistant : aucun compte reel bloque
    statuses = [stack.login(user, "mauvais-mdp-de-test").status_code for _ in range(7)]
    assert statuses[:5] == [401] * 5, statuses
    assert statuses[5] == 429 and statuses[6] == 429, statuses
    blocked = stack.login(user, "mauvais-mdp-de-test")
    assert code_of(blocked) == "rate_limited" and int(blocked.headers["Retry-After"]) > 0
    # Les comptes reels ne sont pas touches.
    assert stack.login("agent1").status_code == 200


def test_d04_jwt_absent_invalide_expire(stack):
    assert stack.req("GET", "/api/auth/me").status_code == 401
    assert stack.req("GET", "/api/clients").status_code == 401
    for bad in ("garbage", "a.b.c", "eyJhbGciOiJub25lIn0.eyJzdWIiOiJ4In0."):
        r = stack.req("GET", "/api/auth/me", bad)
        assert r.status_code == 401 and code_of(r) == "authentication_failed"
    other = stack.req("GET", "/api/auth/me", headers={"Authorization": "Basic YTpi"})
    assert other.status_code == 401
    uid = stack.req("GET", "/api/auth/me", stack.token("agent1")).json()["user_id"]
    expired = stack.probe({"cmd": "mint", "sub": uid, "role": "agent", "ttl": -60})
    r = stack.req("GET", "/api/auth/me", expired)
    assert r.status_code == 401 and code_of(r) == "authentication_failed"
    stack.runtime_secrets.append(expired)
    valid = stack.probe({"cmd": "mint", "sub": uid, "role": "agent", "ttl": 60})
    stack.runtime_secrets.append(valid)
    assert stack.req("GET", "/api/auth/me", valid).status_code == 200      # le jeton forge de test est valide s'il n'est pas expire
    wrong_role = stack.probe({"cmd": "mint", "sub": uid, "role": "admin", "ttl": 60})
    stack.runtime_secrets.append(wrong_role)
    assert stack.req("GET", "/api/auth/me", wrong_role).status_code == 401  # role different du compte


def test_d05_jwt_revoque_apres_logout(stack):
    token = stack.fresh_token("agent1")
    assert stack.req("GET", "/api/auth/me", token).status_code == 200
    out = stack.req("POST", "/api/auth/logout", token)
    assert out.status_code == 200 and out.json() == {"status": "logged_out"}
    for path in ("/api/auth/me", "/api/clients"):
        r = stack.req("GET", path, token)
        assert r.status_code == 401 and code_of(r) == "authentication_failed"
    assert stack.req("POST", "/api/auth/logout", token).status_code == 401


def test_d06_matrice_rbac_403(stack):
    agent, sup = stack.token("agent1"), stack.token("supervisor1")
    aud, adm = stack.token("auditor1"), stack.token("admin1")
    c = stack.enroll()
    face, fp = c.enroll_images()
    files = {"face_image": ("f.png", face, "image/png"), "fingerprint_image": ("p.png", fp, "image/png")}
    form = {"first_name": "T", "last_name": "I", "cnie": "ITEST-D06", "phone": "0",
            "email": "fake@example.test", "consent": "true"}
    body = stack.approval_body(c, "100.00", "itest-d06-key")
    calls = [   # (jeton, methode, chemin, kwargs) -> doit etre 403 authorization_failed
        ("agent", agent, "GET", "/api/audit/events", {}),
        ("agent", agent, "GET", "/api/audit/integrity", {}),
        ("agent", agent, "GET", "/api/metrics", {}),
        ("agent", agent, "POST", f"/api/accounts/{c.account_id}/suspend", {}),
        ("agent", agent, "DELETE", f"/api/templates/{c.template_id}", {}),
        ("agent", agent, "POST", "/api/auth/approval", {"json": body}),
        ("superviseur", sup, "GET", "/api/audit/events", {}),
        ("superviseur", sup, "GET", "/api/metrics", {}),
        ("superviseur", sup, "POST", "/api/withdrawals/alternative", {"json": body}),
        ("auditeur", aud, "GET", "/api/clients", {}),
        ("auditeur", aud, "GET", f"/api/clients/{c.client_id}", {}),
        ("auditeur", aud, "POST", "/api/enroll", {"data": form, "files": files}),
        ("auditeur", aud, "POST", f"/api/accounts/{c.account_id}/suspend", {}),
        ("auditeur", aud, "POST", "/api/auth/approval", {"json": body}),
        ("auditeur", aud, "POST", "/api/withdrawals/alternative", {"json": body}),
        ("auditeur", aud, "GET", "/api/metrics", {}),
        ("admin", adm, "GET", "/api/clients", {}),
        ("admin", adm, "GET", "/api/audit/events", {}),
        ("admin", adm, "GET", "/api/audit/integrity", {}),
        ("admin", adm, "POST", "/api/enroll", {"data": form, "files": files}),
        ("admin", adm, "POST", f"/api/accounts/{c.account_id}/suspend", {}),
        ("admin", adm, "DELETE", f"/api/templates/{c.template_id}", {}),
        ("admin", adm, "POST", "/api/auth/approval", {"json": body}),
        ("admin", adm, "POST", "/api/withdrawals/alternative", {"json": body}),
    ]
    for who, token, method, path, kw in calls:
        r = stack.req(method, path, token, **kw)
        assert r.status_code == 403 and code_of(r) == "authorization_failed", f"{who} {method} {path} : {r.status_code}"
    # Aucun effet de bord : le client est intact.
    detail = stack.client_detail(c)
    assert detail["status"] == "active" and detail["template_status"] == "active"
    assert stack.sql("select count(*) from clients where cnie='ITEST-D06'") == "0"


def test_d07_admin_metriques_desactivees_sans_privilege_metier(stack):
    # L'admin n'a que VIEW_METRICS ; la route est desactivee par defaut (ENABLE_EVALUATION_METRICS=0).
    r = stack.req("GET", "/api/metrics", stack.token("admin1"))
    assert r.status_code == 404 and code_of(r) == "metrics_unavailable"


def test_d08_routes_autorisees_par_role(stack):
    agent, sup = stack.token("agent1"), stack.token("supervisor1")
    aud = stack.token("auditor1")
    assert stack.req("GET", "/api/clients?limit=1", agent).status_code == 200
    assert stack.req("GET", "/api/clients?limit=1", sup).status_code == 200
    assert stack.req("GET", "/api/audit/events?limit=1", aud).status_code == 200
    assert stack.req("GET", "/api/audit/integrity", aud).status_code == 200


def test_d09_route_frontend_protegee_acces_direct():
    pytest.skip("NON EXECUTE : exige un navigateur (pas de Playwright/Selenium dans l'environnement) ; "
                "la garde de route React n'est verifiee par aucun test de cette suite")


def test_d10_redirection_apres_expiration():
    pytest.skip("NON EXECUTE : exige un navigateur ; l'expiration cote API est couverte par test_d04 (401)")
