"""E3-2: role x route matrix over real JWTs, and no drift between routes and ROLE_PERMISSIONS."""

import pytest
from fastapi import Depends, FastAPI
from fastapi.routing import APIRoute

from backend.app.main import app
from backend.app.security_boundary import get_actor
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
    ("DELETE", "/clients/unknown", Permission.MANAGE_TEMPLATES, 404),
    ("POST", "/auth/approval", Permission.ISSUE_APPROVAL, 422),
    # Allowed agent still needs the supervisor's approval token: 401 from that guard.
    ("POST", "/withdrawals/alternative", Permission.EXECUTE_ALTERNATIVE, 401),
    ("GET", "/metrics", Permission.VIEW_METRICS, 200),
    ("GET", "/metrics/real", Permission.VIEW_METRICS, 200),
    ("GET", "/admin/status", Permission.VIEW_CONFIG, 200),
    # Feature flag on (see the tests): an authorised caller with no body gets 422.
    ("POST", "/identify", Permission.IDENTIFY_SUBJECT, 422),
    ("GET", "/audit/events", Permission.VIEW_AUDIT, 200),
    ("GET", "/audit/integrity", Permission.VIEW_AUDIT, 200),
]
#: Routes without a staff permission: public login, or ATM-signed requests.
NON_STAFF_ROUTES = {
    ("POST", "/auth/login"), ("POST", "/auth/challenge"), ("POST", "/verify"),
    ("POST", "/auth/totp/verify"), ("POST", "/withdrawals/authorize"),
}
#: The ONLY staff routes allowed without a permission (E3-6): they concern the
#: caller's own session (who am I, log me out), so every authenticated staff role
#: may use them. They still require a valid staff token (get_actor). Keep minimal.
AUTHENTICATED_ONLY_ROUTES = {("GET", "/auth/me"), ("POST", "/auth/logout")}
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


def _uses_get_actor(dependant):
    return any(
        dependency.call is get_actor or _uses_get_actor(dependency)
        for dependency in dependant.dependencies
    )


EXPECTED_PATHS = {
        ("POST", "/enroll"): Permission.ENROLL_CLIENT,
        ("GET", "/clients"): Permission.VIEW_CLIENTS,
        ("GET", "/clients/{client_id}"): Permission.VIEW_CLIENTS,
        ("GET", "/clients/{client_id}/transactions"): Permission.VIEW_CLIENTS,
        ("POST", "/accounts/{account_id}/suspend"): Permission.SUSPEND_ACCOUNT,
        ("POST", "/accounts/{account_id}/reactivate"): Permission.SUSPEND_ACCOUNT,
        ("PUT", "/templates/{template_id}"): Permission.MANAGE_TEMPLATES,
        ("DELETE", "/templates/{template_id}"): Permission.MANAGE_TEMPLATES,
        ("DELETE", "/clients/{client_id}"): Permission.MANAGE_TEMPLATES,
        ("POST", "/auth/approval"): Permission.ISSUE_APPROVAL,
        ("POST", "/withdrawals/alternative"): Permission.EXECUTE_ALTERNATIVE,
        ("GET", "/metrics"): Permission.VIEW_METRICS,
        ("GET", "/metrics/real"): Permission.VIEW_METRICS,
        ("GET", "/admin/status"): Permission.VIEW_CONFIG,
        ("POST", "/identify"): Permission.IDENTIFY_SUBJECT,
        ("GET", "/audit/events"): Permission.VIEW_AUDIT,
        ("GET", "/audit/integrity"): Permission.VIEW_AUDIT,
}


def _check_no_drift(application):
    seen, authenticated = {}, {}
    for route in _api_routes(application.routes):
        for method in route.methods:
            seen[(method, route.path)] = _route_permissions(route.dependant)
            authenticated[(method, route.path)] = _uses_get_actor(route.dependant)
    for key, permission in EXPECTED_PATHS.items():
        assert seen.pop(key) == {permission}, key
    # The explicit exceptions: no permission, but a staff token is required.
    for key in AUTHENTICATED_ONLY_ROUTES:
        assert seen.pop(key) == set(), key
        assert authenticated[key], key
    # Every other API route is public or ATM-only and asks for no staff permission.
    assert set(seen) == NON_STAFF_ROUTES, set(seen) ^ NON_STAFF_ROUTES
    assert all(not permissions for permissions in seen.values())


def test_every_route_asks_for_exactly_the_documented_permission():
    """The routes and ROLE_PERMISSIONS cannot drift apart silently."""
    assert len(STAFF_ROUTES) == len(EXPECTED_PATHS)
    assert {p for _, _, p, _ in STAFF_ROUTES} == set(EXPECTED_PATHS.values())
    _check_no_drift(app)
    # Each permission used by a route is held by at least one role.
    for permission in EXPECTED_PATHS.values():
        assert any(permission in held for held in ROLE_PERMISSIONS.values())


def test_drift_check_fails_on_a_new_unguarded_route():
    """A route added without a guard (or with only get_actor) is caught."""
    for guard in (None, get_actor):
        fake = FastAPI()
        fake.router.routes.extend(app.router.routes)
        dependencies = [] if guard is None else [Depends(guard)]

        @fake.get("/clients/export", dependencies=dependencies)
        def export():  # pragma: no cover - never called
            return []

        with pytest.raises(AssertionError):
            _check_no_drift(fake)


def _all_staff_routes():
    yield from ((method, path) for method, path, _, _ in STAFF_ROUTES)
    yield from sorted(AUTHENTICATED_ONLY_ROUTES)


def test_without_token_every_staff_route_is_401(secure, monkeypatch):
    monkeypatch.setenv("ENABLE_IDENTIFICATION", "1")
    http = secure["http"]
    for method, path in _all_staff_routes():
        response = _call(http, method, path)
        assert response.status_code == 401, (method, path)
        assert response.json()["detail"]["code"] == "authentication_failed"


def test_a_signed_atm_identity_has_no_staff_access(secure, monkeypatch):
    monkeypatch.setenv("ENABLE_IDENTIFICATION", "1")
    http, atm = secure["http"], secure["atm"]
    for method, path in _all_staff_routes():
        response = _call(http, method, path, _atm_headers(atm.id, method, path))
        assert response.status_code == 401, (method, path)


@pytest.mark.parametrize("role", list(USERS))
def test_role_by_route_matrix(secure, monkeypatch, role):
    monkeypatch.setenv("ENABLE_EVALUATION_METRICS", "1")
    monkeypatch.setenv("ENABLE_IDENTIFICATION", "1")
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
    # E3-6: every staff role may read its own session, then log out (last: it
    # revokes the token used above).
    assert _call(http, "GET", "/auth/me", headers).status_code == 200
    assert _call(http, "POST", "/auth/logout", headers).status_code == 200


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
