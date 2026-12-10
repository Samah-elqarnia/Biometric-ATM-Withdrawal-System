import pytest

from security.authorization.permissions import Permission
from security.authorization.roles import Role, has_permission, require_permission, role_of
from security.errors import AuthorizationError


def test_agent_can_enrol_and_view_but_not_manage_security_state():
    assert has_permission("agent", Permission.ENROLL_CLIENT)
    assert has_permission("agent", Permission.VIEW_CLIENTS)
    assert not has_permission("agent", Permission.MANAGE_TEMPLATES)
    assert not has_permission("agent", Permission.SUSPEND_ACCOUNT)
    assert not has_permission("agent", Permission.VIEW_AUDIT)


def test_supervisor_auditor_and_admin_hold_their_extra_permissions():
    assert has_permission(Role.SUPERVISOR, Permission.MANAGE_TEMPLATES)
    assert not has_permission(Role.SUPERVISOR, Permission.VIEW_AUDIT)
    # E3-2: the auditor reads the journal; the technical admin no longer does.
    assert has_permission(Role.AUDITOR, Permission.VIEW_AUDIT)
    assert not has_permission(Role.ADMIN, Permission.VIEW_AUDIT)
    assert has_permission(Role.ADMIN, Permission.VIEW_METRICS)
    assert has_permission(Role.ADMIN, Permission.VIEW_CONFIG)
    assert not has_permission(Role.SUPERVISOR, Permission.VIEW_CONFIG)
    # S-039: 1:N identification is held by the supervisor only.
    assert has_permission(Role.SUPERVISOR, Permission.IDENTIFY_SUBJECT)
    for other in (Role.AGENT, Role.AUDITOR, Role.ADMIN):
        assert not has_permission(other, Permission.IDENTIFY_SUBJECT)


def test_unknown_role_has_no_permission_and_is_rejected():
    assert not has_permission("root", Permission.VIEW_AUDIT)
    with pytest.raises(AuthorizationError):
        role_of("superuser")


def test_require_permission_raises_for_missing_permission():
    require_permission(Role.AUDITOR, Permission.VIEW_AUDIT)
    with pytest.raises(AuthorizationError):
        require_permission(Role.AGENT, Permission.VIEW_AUDIT)


# E3-2: the documented matrix, role by role (the HTTP side is in backend/app/tests/test_rbac_http.py).
EXPECTED = {
    Role.AGENT: {Permission.ENROLL_CLIENT, Permission.VIEW_CLIENTS, Permission.EXECUTE_ALTERNATIVE},
    Role.SUPERVISOR: {
        Permission.ENROLL_CLIENT, Permission.VIEW_CLIENTS, Permission.MANAGE_TEMPLATES,
        Permission.SUSPEND_ACCOUNT, Permission.ISSUE_APPROVAL, Permission.IDENTIFY_SUBJECT,
    },
    Role.AUDITOR: {Permission.VIEW_AUDIT},
    Role.ADMIN: {Permission.VIEW_METRICS, Permission.VIEW_CONFIG},
}


def test_matrix_matches_the_documented_roles():
    from security.authorization.roles import ROLE_PERMISSIONS

    assert set(ROLE_PERMISSIONS) == set(Role) == set(EXPECTED)
    for role, permissions in EXPECTED.items():
        assert ROLE_PERMISSIONS[role] == permissions, role
    # Separation of duties: nobody both approves and executes the fallback withdrawal.
    for permissions in ROLE_PERMISSIONS.values():
        assert not {Permission.ISSUE_APPROVAL, Permission.EXECUTE_ALTERNATIVE} <= permissions
    # Every permission is held by someone (no dead permission).
    assert set().union(*ROLE_PERMISSIONS.values()) == set(Permission)
