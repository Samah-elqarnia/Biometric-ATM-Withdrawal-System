"""Role-based access control.

Four staff roles exist; the biometric client is never a staff role and never
holds a JWT (an ATM authenticates by signed requests, never as staff).
Permissions are additive and explicit: an unknown role has no permission at
all. This matrix is the single source of truth for the API guards
(``backend.app.security_boundary.require``); a test checks that every staff
route asks for exactly one of these permissions (E3-2).
"""

from __future__ import annotations

from enum import Enum

from security.authorization.permissions import Permission
from security.errors import AuthorizationError


class Role(str, Enum):
    AGENT = "agent"
    SUPERVISOR = "supervisor"
    ADMIN = "admin"
    AUDITOR = "auditor"


ROLE_PERMISSIONS: dict[Role, frozenset[Permission]] = {
    # Branch agent: enrolls and consults clients, executes the branch fallback
    # withdrawal, but never approves it (separation of duties).
    Role.AGENT: frozenset({
        Permission.ENROLL_CLIENT,
        Permission.VIEW_CLIENTS,
        Permission.EXECUTE_ALTERNATIVE,
    }),
    # Supervisor: agent consultation plus security state changes and approvals;
    # never executes the fallback withdrawal he approves.
    Role.SUPERVISOR: frozenset({
        Permission.ENROLL_CLIENT,
        Permission.VIEW_CLIENTS,
        Permission.MANAGE_TEMPLATES,
        Permission.SUSPEND_ACCOUNT,
        Permission.ISSUE_APPROVAL,
        # 1:N identification (S-039): supervisor only, and only when ENABLE_IDENTIFICATION is on.
        Permission.IDENTIFY_SUBJECT,
    }),
    # Auditor / DPO: reads the audit trail and its integrity, nothing else.
    Role.AUDITOR: frozenset({
        Permission.VIEW_AUDIT,
    }),
    # Technical admin: configuration and services only; no client data,
    # no templates, no raw audit events.
    Role.ADMIN: frozenset({
        Permission.VIEW_METRICS,
        Permission.VIEW_CONFIG,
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
