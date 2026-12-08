"""Role-based access control.

Three staff roles exist; the biometric client is never a staff role and never
holds a JWT. Permissions are additive and explicit: an unknown role has no
permission at all.
"""

from __future__ import annotations

from enum import Enum

from security.authorization.permissions import Permission
from security.errors import AuthorizationError


class Role(str, Enum):
    AGENT = "agent"
    SUPERVISOR = "supervisor"
    ADMIN = "admin"


ROLE_PERMISSIONS: dict[Role, frozenset[Permission]] = {
    Role.AGENT: frozenset({
        Permission.ENROLL_CLIENT,
        Permission.VIEW_CLIENTS,
        Permission.ISSUE_APPROVAL,
    }),
    Role.SUPERVISOR: frozenset({
        Permission.ENROLL_CLIENT,
        Permission.VIEW_CLIENTS,
        Permission.MANAGE_TEMPLATES,
        Permission.SUSPEND_ACCOUNT,
        Permission.ISSUE_APPROVAL,
    }),
    Role.ADMIN: frozenset({
        Permission.ENROLL_CLIENT,
        Permission.VIEW_CLIENTS,
        Permission.MANAGE_TEMPLATES,
        Permission.SUSPEND_ACCOUNT,
        Permission.VIEW_AUDIT,
        Permission.ISSUE_APPROVAL,
    }),
}


def role_of(value: str) -> Role:
    try:
        return Role(value)
    except ValueError as exc:
        raise AuthorizationError("Unknown role") from exc


def has_permission(role: str | Role, permission: Permission) -> bool:
    try:
        resolved = role if isinstance(role, Role) else Role(role)
    except ValueError:
        return False
    return permission in ROLE_PERMISSIONS.get(resolved, frozenset())


def require_permission(role: str | Role, permission: Permission) -> None:
    if not has_permission(role, permission):
        raise AuthorizationError(f"Role {getattr(role, 'value', role)!r} lacks {permission.value}")
