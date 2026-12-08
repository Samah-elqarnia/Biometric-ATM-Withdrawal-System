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


def test_supervisor_and_admin_hold_their_extra_permissions():
    assert has_permission(Role.SUPERVISOR, Permission.MANAGE_TEMPLATES)
    assert not has_permission(Role.SUPERVISOR, Permission.VIEW_AUDIT)
    assert has_permission(Role.ADMIN, Permission.VIEW_AUDIT)


def test_unknown_role_has_no_permission_and_is_rejected():
    assert not has_permission("root", Permission.VIEW_AUDIT)
    with pytest.raises(AuthorizationError):
        role_of("superuser")


def test_require_permission_raises_for_missing_permission():
    require_permission(Role.ADMIN, Permission.VIEW_AUDIT)
    with pytest.raises(AuthorizationError):
        require_permission(Role.AGENT, Permission.VIEW_AUDIT)
