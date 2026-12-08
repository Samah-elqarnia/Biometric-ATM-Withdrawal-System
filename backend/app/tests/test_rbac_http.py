"""E3-2: role x route matrix over real JWTs, and no drift between routes and ROLE_PERMISSIONS."""

import pytest
from fastapi.routing import APIRoute

from backend.app.main import app
from backend.app.tests.test_security_flow import _atm_headers, _login, secure  # noqa: F401
from security.authorization import Permission
from security.authorization.roles import ROLE_PERMISSIONS, Role

#: Every staff route, the permission it requires, and the status an AUTHORISED
#: caller gets with an empty/unknown request (anything but 401/403 proves the
#: guard let it through).
STAFF_ROUTES = [
    ("POST", "/enroll", Permission.ENROLL_CLIENT, 422),
    ("GET", "/clients", Permission.VIEW_CLIENTS, 200),
    ("GET", "/clients/unknown", Permission.VIEW_CLIENTS, 404),
    ("GET", "/clients/unknown/transactions", Permission.VIEW_CLIENTS, 404),
    ("POST", "/accounts/unknown/suspend", Permission.SUSPEND_ACCOUNT, 404),
    ("POST", "/accounts/unknown/reactivate", Permission.SUSPEND_ACCOUNT, 404),
    ("PUT", "/templates/unknown", Permission.MANAGE_TEMPLATES, 422),
    ("DELETE", "/templates/unknown", Permission.MANAGE_TEMPLATES, 404),
    ("POST", "/auth/approval", Permission.ISSUE_APPROVAL, 422),
    # Allowed agent still needs the supervisor's approval token: 401 from that guard.
    ("POST", "/withdrawals/alternative", Permission.EXECUTE_ALTERNATIVE, 401),
    ("GET", "/metrics", Permission.VIEW_METRICS, 200),
    ("GET", "/audit/events", Permission.VIEW_AUDIT, 200),
    ("GET", "/audit/integrity", Permission.VIEW_AUDIT, 200),
]
#: Routes without a staff permission: public login, or ATM-signed requests.
NON_STAFF_ROUTES = {
    ("POST", "/auth/login"), ("POST", "/auth/challenge"), ("POST", "/verify"),
    ("POST", "/auth/totp/verify"), ("POST", "/withdrawals/authorize"),
}
USERS = {
    Role.AGENT: "agent-e2e", Role.SUPERVISOR: "supervisor-e2e",
    Role.AUDITOR: "auditor-e2e", Role.ADMIN: "admin-e2e",
}


def _call(http, method, path, headers=None):
    return http.request(method, path, headers=headers or {})


def _api_routes(routes):
    """APIRoutes of the app, also inside FastAPI's included-router wrappers."""
    for route in routes:
        if isinstance(route, APIRoute):
            yield route
        elif hasattr(route, "original_router"):
            yield from _api_routes(route.original_router.routes)
        elif hasattr(route, "routes"):
            yield from _api_routes(route.routes)


def _route_permissions(dependant):
    found = set()
    for dependency in dependant.dependencies:
        permission = getattr(dependency.call, "required_permission", None)
        if permission is not None:
            found.add(permission)
        found |= _route_permissions(dependency)
    return found


def test_every_route_asks_for_exactly_the_documented_permission():
    """The routes and ROLE_PERMISSIONS cannot drift apart silently."""
    expected_paths = {
        ("POST", "/enroll"): Permission.ENROLL_CLIENT,
        ("GET", "/clients"): Permission.VIEW_CLIENTS,
        ("GET", "/clients/{client_id}"): Permission.VIEW_CLIENTS,
        ("GET", "/clients/{client_id}/transactions"): Permission.VIEW_CLIENTS,
        ("POST", "/accounts/{account_id}/suspend"): Permission.SUSPEND_ACCOUNT,
        ("POST", "/accounts/{account_id}/reactivate"): Permission.SUSPEND_ACCOUNT,
        ("PUT", "/templates/{template_id}"): Permission.MANAGE_TEMPLATES,
        ("DELETE", "/templates/{template_id}"): Permission.MANAGE_TEMPLATES,
        ("POST", "/auth/approval"): Permission.ISSUE_APPROVAL,
        ("POST", "/withdrawals/alternative"): Permission.EXECUTE_ALTERNATIVE,
        ("GET", "/metrics"): Permission.VIEW_METRICS,
        ("GET", "/audit/events"): Permission.VIEW_AUDIT,
        ("GET", "/audit/integrity"): Permission.VIEW_AUDIT,
    }
    assert len(STAFF_ROUTES) == len(expected_paths)
    assert {p for _, _, p, _ in STAFF_ROUTES} == set(expected_paths.values())
    seen = {}
    for route in _api_routes(app.routes):
        for method in route.methods:
            seen[(method, route.path)] = _route_permissions(route.dependant)
    for key, permission in expected_paths.items():
        assert seen.pop(key) == {permission}, key
    # Every other API route is public or ATM-only and asks for no staff permission.
    assert set(seen) == NON_STAFF_ROUTES
    assert all(not permissions for permissions in seen.values())
    # Each permission used by a route is held by at least one role.
    for permission in expected_paths.values():
        assert any(permission in held for held in ROLE_PERMISSIONS.values())


def test_without_token_every_staff_route_is_401(secure):
    http = secure["http"]
    for method, path, _, _ in STAFF_ROUTES:
        response = _call(http, method, path)
        assert response.status_code == 401, (method, path)
        assert response.json()["detail"]["code"] == "authentication_failed"


def test_a_signed_atm_identity_has_no_staff_access(secure):
    http, atm = secure["http"], secure["atm"]
    for method, path, _, _ in STAFF_ROUTES:
        response = _call(http, method, path, _atm_headers(atm.id, method, path))
        assert response.status_code == 401, (method, path)


@pytest.mark.parametrize("role", list(USERS))
def test_role_by_route_matrix(secure, monkeypatch, role):
    monkeypatch.setenv("ENABLE_EVALUATION_METRICS", "1")
    http = secure["http"]
    headers = _login(http, USERS[role])
    for method, path, permission, allowed_status in STAFF_ROUTES:
        response = _call(http, method, path, headers)
        if permission in ROLE_PERMISSIONS[role]:
            assert response.status_code == allowed_status, (role, method, path, response.text)
        else:
            assert response.status_code == 403, (role, method, path, response.text)
            assert response.json()["detail"] == {
                "code": "authorization_failed",
                "message": f"Permission {permission.value!r} required",
            }


def test_auditor_and_admin_scopes(secure, monkeypatch):
    """Spelled out for the report: auditor = journal only; admin = metrics only."""
    monkeypatch.setenv("ENABLE_EVALUATION_METRICS", "1")
    http = secure["http"]
    auditor = _login(http, "auditor-e2e")
    admin = _login(http, "admin-e2e")
    assert http.get("/audit/events", headers=auditor).status_code == 200
    assert http.get("/audit/integrity", headers=auditor).json()["valid"] is True
    assert http.get("/clients", headers=auditor).status_code == 403
    assert http.get("/metrics", headers=auditor).status_code == 403
    assert http.get("/audit/events", headers=admin).status_code == 403
    assert http.get("/clients", headers=admin).status_code == 403
    assert http.delete("/templates/unknown", headers=admin).status_code == 403
    assert http.get("/metrics", headers=admin).status_code == 200
    login = http.post("/auth/login", json={"username": "auditor-e2e", "password": "e2e-staff-password-1234"})
    assert login.json()["role"] == "auditor"
