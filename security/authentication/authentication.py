"""Staff credential verification and token issuance."""

from __future__ import annotations

from security.authentication.jwt_handler import (
    ACCESS,
    APPROVAL,
    TokenClaims,
    create_token,
    decode_token,
)
from security.authentication.password_hashing import (
    password_needs_rehash,
    verify_dummy_password,
    verify_password,
)
from security.errors import AuthenticationError

#: Role allowed to countersign a fallback withdrawal; checked twice: when the
#: approval is issued and when it is presented.
APPROVER_ROLE = "supervisor"


def verify_credentials(stored_hash: str | None, password: str) -> bool:
    """Verify a login; an unknown username costs the same as a wrong password."""
    if not stored_hash:
        verify_dummy_password(password)
        return False
    return verify_password(stored_hash, password)


def needs_rehash(stored_hash: str) -> bool:
    return password_needs_rehash(stored_hash)


def issue_access_token(user_id: str, role: str) -> str:
    return create_token(user_id, role, token_type=ACCESS)


def issue_approval_token(supervisor_id: str, operation_digest: str) -> str:
    """Approval bound to one operation: it is useless for any other payload."""
    if not operation_digest:
        raise AuthenticationError("An approval requires an operation digest")
    return create_token(
        supervisor_id,
        APPROVER_ROLE,
        token_type=APPROVAL,
        extra={"operation_digest": operation_digest},
    )


def read_approval(token: str) -> TokenClaims:
    claims = decode_token(token, expected_type=APPROVAL)
    if claims.role != APPROVER_ROLE:
        raise AuthenticationError("Supervisor role required for an approval")
    digest = claims.claims.get("operation_digest")
    if not isinstance(digest, str) or len(digest) != 64:
        raise AuthenticationError("Approval is not bound to an operation")
    return claims
