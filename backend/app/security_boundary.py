"""Authentication and authorization boundary for every staff/ATM route.

Three sources of identity are accepted, and only these:

* staff: a short-lived JWT in ``Authorization: Bearer`` (issued by
  ``POST /auth/login``), re-checked against the ``users`` row so a suspended
  account loses access immediately;
* ATM: HMAC-signed headers ``X-ATM-ID``, ``X-ATM-Timestamp``, ``X-ATM-Nonce``
  and ``X-ATM-Signature`` (covering method, path with its query string and the
  SHA-256 of the body), with clock skew and single-use nonce checks;
* supervisor: a separate approval token in ``X-Supervisor-Approval`` whose
  ``operation_digest`` claim binds it to one operation.

No role, ATM id or approval is ever read from a body field or a plain header.
Tests may replace these dependencies with trusted simulated actors.
"""

from __future__ import annotations

import hmac
from dataclasses import dataclass
from datetime import datetime

from fastapi import Depends, Header, HTTPException, Request
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy.orm import Session

from backend.app.database.connection import get_db
from backend.app.raw_body import raw_body
from backend.app.models import AtmDevice, RevokedToken, User
from security.anti_replay.nonce_manager import ATM_NONCES
from security.authentication.atm_auth import (
    ATM_ID_HEADER,
    ATM_NONCE_HEADER,
    ATM_SIGNATURE_HEADER,
    ATM_TIMESTAMP_HEADER,
    INVALID_ATM_AUTHENTICATION,
    verify_request,
)
from security.authentication.authentication import read_approval
from security.authentication.jwt_handler import decode_token
from security.authorization import Permission, has_permission
from security.config import atm_secrets
from security.errors import SecurityError
from security.transaction_security.transaction_integrity import (
    transaction_digest,
    verify_digest,
)

SUPERVISOR_APPROVAL_HEADER = "X-Supervisor-Approval"
TRANSACTION_SIGNATURE_HEADER = "X-Transaction-Signature"

_bearer = HTTPBearer(auto_error=False)

#: Nonce store used by get_atm; the in-memory default is replaced by a database-backed
#: one at startup (see backend/app/services/persistent_state.py).
NONCES = ATM_NONCES


@dataclass(frozen=True)
class Actor:
    id: str
    role: str
    # Filled by get_actor from the presented token (E3-6: /auth/me, /auth/logout).
    username: str = ""
    token_jti: str | None = None
    token_expires_at: datetime | None = None


@dataclass(frozen=True)
class SupervisorApproval:
    """A verified approval, useless unless its digest matches the operation.

    ``jti`` is the token identifier: it is recorded once the operation runs, so
    the same approval cannot authorise a second withdrawal (E3-6).
    """

    id: str
    role: str
    operation_digest: str
    jti: str = ""
    expires_at: datetime | None = None


def http_error(exc: SecurityError, *, authenticate: bool = False) -> HTTPException:
    headers = {"WWW-Authenticate": "Bearer"} if authenticate else {}
    retry_after = getattr(exc, "retry_after", None)
    if retry_after:
        headers["Retry-After"] = str(retry_after)  # 429 rate_limited (E3-3)
    return HTTPException(exc.status_code, exc.as_detail(), headers=headers or None)


def _unauthorized(message: str) -> HTTPException:
    return HTTPException(
        401, {"code": "authentication_failed", "message": message},
        headers={"WWW-Authenticate": "Bearer"},
    )


def _forbidden(message: str, code: str = "authorization_failed") -> HTTPException:
    return HTTPException(403, {"code": code, "message": message})


def get_actor(
    credentials: HTTPAuthorizationCredentials | None = Depends(_bearer),
    db: Session = Depends(get_db),
) -> Actor:
    if credentials is None or credentials.scheme.lower() != "bearer":
        raise _unauthorized("Staff bearer token required")
    try:
        claims = decode_token(credentials.credentials)
    except SecurityError as exc:
        raise http_error(exc, authenticate=True) from exc
    user = db.get(User, claims.subject)
    if user is None or user.status != "active":
        raise _unauthorized("Staff account is not active")
    if user.role != claims.role:
        # A role changed after the token was issued: the token must be renewed.
        raise _unauthorized("Token role no longer matches the account")
    # E3-6: a token revoked by /auth/logout is refused until it expires (one
    # primary-key lookup). Same 401 authentication_failed, generic message.
    if db.get(RevokedToken, claims.jti) is not None:
        raise _unauthorized("Token is no longer valid")
    return Actor(
        id=user.id, role=user.role, username=user.username,
        token_jti=claims.jti, token_expires_at=claims.expires_at,
    )


async def get_atm(
    request: Request,
    atm_id: str | None = Header(None, alias=ATM_ID_HEADER),
    timestamp: str | None = Header(None, alias=ATM_TIMESTAMP_HEADER),
    nonce: str | None = Header(None, alias=ATM_NONCE_HEADER),
    signature: str | None = Header(None, alias=ATM_SIGNATURE_HEADER),
    db: Session = Depends(get_db),
) -> str:
    try:
        secrets = atm_secrets()
    except SecurityError as exc:
        raise http_error(exc) from exc
    # The raw bytes are signed (E3-5); the middleware records them as the route
    # handler consumes them, so neither side starves the other.
    body = await raw_body(request)
    try:
        authenticated = verify_request(
            atm_id=atm_id or "",
            timestamp=timestamp or "",
            nonce=nonce or "",
            signature=signature or "",
            method=request.method,
            path=request.url.path,
            query=request.url.query,   # E3-5: the query string is signed too
            body=body,
            secret=secrets.get(atm_id or ""),
            nonces=NONCES,
        )
    except SecurityError as exc:
        raise http_error(exc, authenticate=True) from exc
    device = db.get(AtmDevice, authenticated)
    if device is None or device.status != "active":
        raise _forbidden("ATM device is not active")
    return authenticated


def require_signed_transaction(
    *,
    atm_id: str,
    signature: str | None,
    client_id: str,
    account_id: str,
    amount: object,
    session_id: str,
    challenge_id: str,
    idempotency_key: str,
) -> None:
    """The ATM must sign the exact withdrawal it asks the backend to execute."""
    if not signature:
        raise _unauthorized("Signed transaction required")
    try:
        secrets = atm_secrets()
    except SecurityError as exc:
        raise http_error(exc) from exc
    secret = secrets.get(atm_id)
    if secret is None:
        raise _unauthorized(INVALID_ATM_AUTHENTICATION)  # E3-13: no "unknown ATM" hint
    digest = transaction_digest(
        kind="withdrawal", client_id=client_id, account_id=account_id,
        amount=amount, idempotency_key=idempotency_key, session_id=session_id,
        challenge_id=challenge_id, atm_id=atm_id,
    )
    try:
        verify_digest(secret, digest, signature)
    except SecurityError as exc:
        raise http_error(exc) from exc


def require(permission: Permission):
    """FastAPI dependency: an authenticated staff member holding ``permission``.

    The role -> permission matrix lives in ``security.authorization.roles``
    (E3-2); routes never list roles themselves. 401 without a valid token
    (``get_actor``), 403 ``authorization_failed`` with a wrong role.
    """

    def dependency(actor: Actor = Depends(get_actor)) -> Actor:
        if not has_permission(actor.role, permission):
            raise _forbidden(f"Permission {permission.value!r} required")
        return actor

    dependency.required_permission = permission  # read by the RBAC drift test
    dependency.__name__ = f"require_{permission.value}"
    return dependency


def get_supervisor_approval(
    approval: str | None = Header(None, alias=SUPERVISOR_APPROVAL_HEADER),
) -> SupervisorApproval:
    """A distinct supervisor approval, cryptographically bound to one operation."""
    if not approval:
        raise _unauthorized("Supervisor approval token required")
    try:
        claims = read_approval(approval)
    except SecurityError as exc:
        raise http_error(exc, authenticate=True) from exc
    return SupervisorApproval(
        id=claims.subject,
        role=claims.role,
        operation_digest=str(claims.claims["operation_digest"]),
        jti=claims.jti,
        expires_at=claims.expires_at,
    )


def require_matching_approval(approval: SupervisorApproval, expected_digest: str) -> None:
    if not hmac.compare_digest(approval.operation_digest, expected_digest):
        # P2-004: its own code, so a bound-to-another-operation refusal is not
        # mixed with a missing permission.
        raise _forbidden(
            "Supervisor approval is bound to a different operation",
            code="approval_mismatch",
        )
