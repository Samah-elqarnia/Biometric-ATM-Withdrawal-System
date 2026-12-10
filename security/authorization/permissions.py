"""Named permissions used by the API layer."""

from __future__ import annotations

from enum import Enum


class Permission(str, Enum):
    ENROLL_CLIENT = "enroll_client"
    VIEW_CLIENTS = "view_clients"
    MANAGE_TEMPLATES = "manage_templates"
    SUSPEND_ACCOUNT = "suspend_account"
    VIEW_AUDIT = "view_audit"
    ISSUE_APPROVAL = "issue_approval"
    EXECUTE_ALTERNATIVE = "execute_alternative"
    VIEW_METRICS = "view_metrics"
    VIEW_CONFIG = "view_config"
    IDENTIFY_SUBJECT = "identify_subject"
