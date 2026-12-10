"""Typed security failures.

Each error carries the HTTP status the API layer must return, so a failure can
never be reported as success by accident.
"""

from __future__ import annotations


class SecurityError(Exception):
    """Base class for every refused security operation."""

    code = "security_error"
    status_code = 400

    def __init__(self, message: str = "") -> None:
        super().__init__(message or self.code)
        self.message = message or self.code

    def as_detail(self) -> dict[str, str]:
        """Body safe to return to a client: no secret, no internal detail."""
        return {"code": self.code, "message": self.message}


class SecurityConfigurationError(SecurityError):
    """A required key or setting is missing or malformed (fail closed)."""

    code = "security_misconfigured"
    status_code = 503
    #: E3-7: the real reason (which variable is missing) stays in the server
    #: logs (``self.message``); the client only learns the service is unavailable.
    public_message = "Security service is not configured"

    def as_detail(self) -> dict[str, str]:
        return {"code": self.code, "message": self.public_message}


class AuthenticationError(SecurityError):
    code = "authentication_failed"
    status_code = 401


class AuthorizationError(SecurityError):
    code = "authorization_failed"
    status_code = 403


class ReplayError(SecurityError):
    code = "replay_detected"
    status_code = 409


class IntegrityError(SecurityError):
    """A signature, tag, HMAC chain or bound field no longer matches."""

    code = "integrity_failure"
    status_code = 422


class RateLimitError(SecurityError):
    code = "rate_limited"
    status_code = 429
    #: Seconds until the budget is available again (sent as ``Retry-After``).
    retry_after: int | None = None
