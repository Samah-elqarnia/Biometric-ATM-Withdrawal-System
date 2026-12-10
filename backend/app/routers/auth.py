import time
from datetime import datetime, timezone

from fastapi import APIRouter, Depends, HTTPException, Request
from sqlalchemy import delete, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from backend.app.config import SESSION_TTL_SECONDS
from backend.app.database.connection import get_db
from backend.app.models import AuthSession, RevokedToken, TotpSecret, User
from backend.app.schemas.security import (
    ApprovalIn, ApprovalOut, LoginIn, LogoutOut, MeOut, TokenOut, TotpVerifyIn,
    TotpVerifyOut,
)
from backend.app.security_boundary import (
    http_error, require, get_actor, get_atm, Actor,
)
from backend.app.services.audit_service import record
from backend.app.services.fallback_service import operation_digest_for
from backend.app.services.template_cipher import decrypt_client_secret
from backend.app.services.withdrawal_service import blocked_session_error, register_totp_failure
from security.authentication.authentication import (
    issue_access_token, issue_approval_token, needs_rehash, verify_credentials,
)
from security.authentication.password_hashing import hash_password
from security.config import (
    access_token_ttl_seconds, approval_token_ttl_seconds, audit_hmac_key, jwt_secret,
    login_max_attempts, login_window_seconds,
)
from security.authorization import Permission
from security.errors import ReplayError, SecurityError
from security.rate_limiting.limiter import RateLimiter
from security.totp.totp_service import verify_code

router = APIRouter()

LOGIN_LIMITER = RateLimiter(
    limit=login_max_attempts(), window_seconds=login_window_seconds()
)
LOGIN_IP_LIMITER = RateLimiter(limit=login_max_attempts() * 4, window_seconds=login_window_seconds())
TOTP_LIMITER = RateLimiter(limit=5, window_seconds=60)
_TOTP_AUDIT_WINDOW_SECONDS = 60.0
_TOTP_AUDIT_MAX_TRACKED = 1000
_TOTP_AUDITED: dict[str, float] = {}


def _should_audit_totp_throttle(session_id: str) -> bool:
    """True at most once per session and window (bounded memory)."""
    now = time.monotonic()
    if len(_TOTP_AUDITED) >= _TOTP_AUDIT_MAX_TRACKED:
        for key in [k for k, t in _TOTP_AUDITED.items() if now - t >= _TOTP_AUDIT_WINDOW_SECONDS]:
            del _TOTP_AUDITED[key]
        if len(_TOTP_AUDITED) >= _TOTP_AUDIT_MAX_TRACKED:
            return False
    last = _TOTP_AUDITED.get(session_id)
    if last is not None and now - last < _TOTP_AUDIT_WINDOW_SECONDS:
        return False
    _TOTP_AUDITED[session_id] = now
    return True


def _session_valid(session: AuthSession) -> bool:
    expires_at = session.expires_at
    if expires_at.tzinfo is None:
        expires_at = expires_at.replace(tzinfo=timezone.utc)
    return expires_at > datetime.now(timezone.utc)


@router.post("/auth/login", response_model=TokenOut)
def login(
    payload: LoginIn, request: Request, db: Session = Depends(get_db),
) -> TokenOut:
    # G9 retouch: the keys a login needs are read FIRST, before any quota is
    # reserved and before the password is checked. A misconfigured server answers
    # 503 security_misconfigured whatever the password, and consumes no quota.
    jwt_secret()
    audit_hmac_key()
    username = payload.username.strip()
    user_key = f"user:{username.lower()}"
    # Behind a reverse proxy, uvicorn needs --proxy-headers --forwarded-allow-ips
    # for this to be the real client IP (see backend/README.md).
    client_host = request.client.host if request.client else "unknown"
    ip_key = f"ip:{client_host}"
    # E3-3: reserve one unit on each budget BEFORE checking the password (atomic
    # under the limiter lock, so concurrent guesses cannot all slip through), and
    # refund it on success. Order: IP first, then account; if the account is
    # already blocked, the IP unit of this refused request is refunded.
    try:
        ip_window = LOGIN_IP_LIMITER.hit(ip_key)
        try:
            LOGIN_LIMITER.hit(user_key)
        except SecurityError:
            LOGIN_IP_LIMITER.refund(ip_key, ip_window)
            raise
    except SecurityError as exc:
        record(db, "staff_login_blocked", detail=username[:60])
        db.commit()
        raise http_error(exc) from exc

    user = db.scalar(select(User).where(User.username == username))
    credentials_ok = verify_credentials(user.password_hash if user else None, payload.password)
    if not credentials_ok or user is None or user.status != "active":
        # B2: an inactive account with the RIGHT password gets exactly the same answer
        # as a wrong password (same code, status, body), so the client cannot learn
        # that the account exists. Only the server-side audit keeps the real cause.
        record(
            db, "staff_login_failed", subject_id=user.id if user else None,
            detail=username[:60] if not credentials_ok else "inactive",
        )
        db.commit()
        raise HTTPException(
            401, {"code": "authentication_failed", "message": "Invalid credentials"},
            headers={"WWW-Authenticate": "Bearer"},
        )
    if needs_rehash(user.password_hash):
        user.password_hash = hash_password(payload.password)
    # Success: the account starts over; the IP only gets back THIS request's
    # unit. The IP window is never cleared, so a valid account cannot be used
    # to wipe the failures of a password-spraying run.
    LOGIN_LIMITER.reset(user_key)
    LOGIN_IP_LIMITER.refund(ip_key, ip_window)  # only to the window that reserved it
    # E3-7: issue the token BEFORE journaling the success, so that no
    # "staff_login" event is committed when no token can be issued (missing
    # JWT_SECRET -> 503 security_misconfigured, nothing written).
    access_token = issue_access_token(user.id, user.role)
    record(db, "staff_login", actor_id=user.id, detail=user.role)
    db.commit()
    return TokenOut(
        access_token=access_token,
        role=user.role, expires_in=access_token_ttl_seconds(),
    )


@router.post("/auth/logout", response_model=LogoutOut)
def logout(db: Session = Depends(get_db), actor: Actor = Depends(get_actor)) -> LogoutOut:
    """E3-6: revoke the presented access token until it expires (any staff role)."""
    now = datetime.now(timezone.utc)
    # Opportunistic cleanup: revocations of tokens that expired anyway are useless.
    db.execute(delete(RevokedToken).where(RevokedToken.expires_at < now))
    db.add(RevokedToken(jti=actor.token_jti, expires_at=actor.token_expires_at, revoked_at=now))
    # The event names the user only: never the token nor its jti.
    record(db, "staff_logout", actor_id=actor.id, detail=actor.role)
    try:
        db.commit()
    except IntegrityError as exc:
        # Two concurrent logouts with the same token: the other one won.
        db.rollback()
        raise HTTPException(
            401, {"code": "authentication_failed", "message": "Token is no longer valid"},
            headers={"WWW-Authenticate": "Bearer"},
        ) from exc
    return LogoutOut()


@router.get("/auth/me", response_model=MeOut)
def me(actor: Actor = Depends(get_actor)) -> MeOut:
    """E3-6: who is logged in, for the staff portal (any staff role)."""
    return MeOut(
        user_id=actor.id, username=actor.username, role=actor.role,
        expires_at=actor.token_expires_at,
    )


@router.post("/auth/totp/verify", response_model=TotpVerifyOut)
def totp_verify(
    payload: TotpVerifyIn,
    db: Session = Depends(get_db),
    atm_id: str = Depends(get_atm),
) -> TotpVerifyOut:
    try:
        TOTP_LIMITER.hit(f"session:{payload.session_id}")
    except SecurityError as exc:
        # E3-9: journal the throttling (audit only; the 5/min limit and the 429
        # answer are unchanged and the verification session is not blocked).
        # At most one audit event per session and window, so a flood of requests
        # cannot grow the audit chain without bound; a failing audit write never
        # changes the 429 answer.
        if _should_audit_totp_throttle(payload.session_id):
            try:
                known = db.get(AuthSession, payload.session_id)
                record(
                    db, "totp_rate_limited",
                    subject_id=known.client_id if known else None,
                    detail=payload.session_id[:60],
                )
                db.commit()
            except Exception:  # noqa: BLE001 - never alter the 429 answer
                db.rollback()
        raise http_error(exc) from exc
    session = db.get(AuthSession, payload.session_id)
    if session is None or session.atm_id != atm_id:
        raise HTTPException(404, "Verification session not found")
    if session.status == "blocked":
        raise blocked_session_error(db, session)
    if session.status != "verified" or not _session_valid(session):
        raise HTTPException(409, "Verification session expired or already used")
    secret_row = db.get(TotpSecret, session.client_id)
    if secret_row is None:
        raise HTTPException(403, "No second factor enrolled for this client")
    secret = decrypt_client_secret(
        session.client_id, secret_row.ciphertext, secret_row.key_version
    ).decode("ascii")
    try:
        step = verify_code(secret, payload.code, last_used_step=secret_row.last_used_step)
    except ReplayError as exc:
        record(db, "totp_replayed", subject_id=session.client_id, detail=session.id)
        db.commit()
        raise http_error(exc) from exc
    except SecurityError as exc:
        record(db, "totp_failed", subject_id=session.client_id, detail=session.id)
        locked = register_totp_failure(db, session)  # third failure: lock, 429 fallback_required
        if locked is not None:
            raise locked from exc
        db.commit()
        if exc.code == "authentication_failed":
            # P2-006: a wrong code has its own code; it can no longer be confused
            # with a refused ATM signature (both were 401 authentication_failed).
            raise HTTPException(
                401, {"code": "totp_invalid", "message": "Invalid TOTP code"},
                headers={"WWW-Authenticate": "Bearer"},
            ) from exc
        raise http_error(exc, authenticate=True) from exc
    secret_row.last_used_step = step
    session.totp_verified = True
    record(db, "totp_verified", subject_id=session.client_id, detail=session.id)
    db.commit()
    return TotpVerifyOut(session_id=session.id, verified=True)


@router.post("/auth/approval", response_model=ApprovalOut)
def approval(
    payload: ApprovalIn,
    db: Session = Depends(get_db),
    actor: Actor = Depends(require(Permission.ISSUE_APPROVAL)),
) -> ApprovalOut:
    digest = operation_digest_for(
        payload.client_id, payload.account_id, payload.amount,
        payload.idempotency_key, payload.cnie_checked,
    )
    record(
        db, "supervisor_approval_issued", actor_id=actor.id,
        subject_id=payload.client_id, detail=payload.idempotency_key,
    )
    db.commit()
    return ApprovalOut(
        approval_token=issue_approval_token(actor.id, digest),
        operation_digest=digest,
        expires_in=approval_token_ttl_seconds(),
    )


__all__ = ["router", "SESSION_TTL_SECONDS"]
