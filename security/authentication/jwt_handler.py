"""JWT access and approval tokens.

Only HS256 is accepted, the algorithm list is fixed during verification (no
``alg: none`` and no algorithm confusion), and ``exp``, ``iat``, ``iss``,
``aud``, ``sub``, ``jti`` and ``typ`` are required. Every token carries a
``jti`` so a revocation list can be added without changing the format.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from typing import Any, Mapping
from uuid import uuid4

import jwt

from security.config import (
    access_token_ttl_seconds,
    approval_token_ttl_seconds,
    jwt_algorithm,
    jwt_audience,
    jwt_issuer,
    jwt_secret,
)
from security.errors import AuthenticationError

ACCESS = "access"
APPROVAL = "approval"


@dataclass(frozen=True)
class TokenClaims:
    subject: str
    role: str
    token_type: str
    jti: str
    issued_at: datetime
    expires_at: datetime
    claims: Mapping[str, Any]

    def extra(self, name: str) -> Any:
        return self.claims.get(name)


def _now() -> datetime:
    return datetime.now(timezone.utc)


def create_token(
    subject: str,
    role: str,
    *,
    token_type: str = ACCESS,
    ttl_seconds: int | None = None,
    extra: Mapping[str, Any] | None = None,
    secret: bytes | None = None,
    now: datetime | None = None,
) -> str:
    if not subject or not role:
        raise AuthenticationError("Token subject and role are required")
    issued = now or _now()
    if issued.tzinfo is None:
        issued = issued.replace(tzinfo=timezone.utc)
    ttl = ttl_seconds
    if ttl is None:
        ttl = (
            approval_token_ttl_seconds()
            if token_type == APPROVAL
            else access_token_ttl_seconds()
        )
    payload: dict[str, Any] = {
        "sub": subject,
        "role": role,
        "typ": token_type,
        "jti": str(uuid4()),
        "iat": int(issued.timestamp()),
        "exp": int((issued + timedelta(seconds=ttl)).timestamp()),
        "iss": jwt_issuer(),
        "aud": jwt_audience(),
    }
    if extra:
        reserved = payload.keys() & extra.keys()
        if reserved:
            raise AuthenticationError(
                f"Token extras cannot override reserved claims: {sorted(reserved)}"
            )
        payload.update(extra)
    return jwt.encode(payload, secret or jwt_secret(), algorithm=jwt_algorithm())


def decode_token(
    token: str,
    *,
    expected_type: str = ACCESS,
    secret: bytes | None = None,
) -> TokenClaims:
    if not token:
        raise AuthenticationError("Missing token")
    try:
        payload = jwt.decode(
            token,
            secret or jwt_secret(),
            algorithms=[jwt_algorithm()],
            audience=jwt_audience(),
            issuer=jwt_issuer(),
            options={
                "require": ["exp", "iat", "sub", "jti", "typ", "iss", "aud"],
                "verify_signature": True,
            },
        )
    except jwt.ExpiredSignatureError as exc:
        raise AuthenticationError("Token expired") from exc
    except jwt.PyJWTError as exc:
        raise AuthenticationError("Token signature or claims are invalid") from exc

    if payload.get("typ") != expected_type:
        raise AuthenticationError("Unexpected token type")
    subject = payload.get("sub")
    role = payload.get("role")
    if not isinstance(subject, str) or not isinstance(role, str):
        raise AuthenticationError("Token is missing subject or role")
    try:
        issued_at = datetime.fromtimestamp(int(payload["iat"]), tz=timezone.utc)
        expires_at = datetime.fromtimestamp(int(payload["exp"]), tz=timezone.utc)
    except (KeyError, TypeError, ValueError) as exc:
        raise AuthenticationError("Token timestamps are invalid") from exc
    return TokenClaims(
        subject=subject,
        role=role,
        token_type=expected_type,
        jti=str(payload["jti"]),
        issued_at=issued_at,
        expires_at=expires_at,
        claims=payload,
    )
