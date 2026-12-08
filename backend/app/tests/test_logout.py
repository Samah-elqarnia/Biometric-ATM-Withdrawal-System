"""E3-6: /auth/logout revokes the presented token (stored in revoked_tokens), /auth/me."""

from datetime import datetime, timedelta, timezone

from sqlalchemy import select

from backend.app.models import AuditEvent, RevokedToken, User
from backend.app.services.audit_service import verify_stored_chain
from backend.app.tests.test_security_flow import _login, secure  # noqa: F401
from security.authentication.jwt_handler import create_token

REVOKED = {"code": "authentication_failed", "message": "Token is no longer valid"}


def test_logout_revokes_only_the_presented_token(secure):
    http, db = secure["http"], secure["db"]
    first = _login(http, "agent-e2e")
    second = _login(http, "agent-e2e")  # another session of the same user
    other = _login(http, "supervisor-e2e")  # another user

    response = http.post("/auth/logout", headers=first)
    assert response.status_code == 200
    assert response.json() == {"status": "logged_out"}

    # The same token no longer works: /auth/me and a business route.
    for response in (http.get("/auth/me", headers=first), http.get("/clients", headers=first)):
        assert response.status_code == 401
        assert response.json() == {"detail": REVOKED}
        assert response.headers["www-authenticate"] == "Bearer"
    # A second logout with the same token is refused too.
    assert http.post("/auth/logout", headers=first).status_code == 401

    # The other token of the same user, and the other user's token, are unaffected.
    assert http.get("/clients", headers=second).status_code == 200
    assert http.get("/auth/me", headers=second).status_code == 200
    assert http.get("/clients", headers=other).status_code == 200
    assert db.query(RevokedToken).count() == 1


def test_me_returns_exactly_the_session_fields(secure):
    http, db = secure["http"], secure["db"]
    login = http.post("/auth/login", json={
        "username": "auditor-e2e", "password": "e2e-staff-password-1234",
    }).json()
    headers = {"Authorization": f"Bearer {login['access_token']}"}
    body = http.get("/auth/me", headers=headers).json()
    user = db.scalar(select(User).where(User.username == "auditor-e2e"))
    assert set(body) == {"user_id", "username", "role", "expires_at"}
    assert body["user_id"] == user.id
    assert body["username"] == "auditor-e2e"
    assert body["role"] == "auditor"
    expires_at = datetime.fromisoformat(body["expires_at"])
    remaining = (expires_at - datetime.now(timezone.utc)).total_seconds()
    assert 0 < remaining <= login["expires_in"]
    for secret in (user.password_hash, login["access_token"]):
        assert secret not in str(body)


def test_expired_token_is_401(secure):
    http, db = secure["http"], secure["db"]
    user = db.scalar(select(User).where(User.username == "agent-e2e"))
    token = create_token(
        user.id, user.role, ttl_seconds=60,
        now=datetime.now(timezone.utc) - timedelta(minutes=5),
    )
    for method, path in (("GET", "/auth/me"), ("POST", "/auth/logout")):
        response = http.request(method, path, headers={"Authorization": f"Bearer {token}"})
        assert response.status_code == 401
        assert response.json()["detail"]["code"] == "authentication_failed"


def test_logout_purges_expired_revocations(secure):
    http, db = secure["http"], secure["db"]
    now = datetime.now(timezone.utc)
    db.add_all([
        RevokedToken(jti="old-1", expires_at=now - timedelta(hours=1)),
        RevokedToken(jti="old-2", expires_at=now - timedelta(seconds=1)),
        RevokedToken(jti="still-valid", expires_at=now + timedelta(minutes=10)),
    ])
    db.commit()
    assert http.post("/auth/logout", headers=_login(http, "agent-e2e")).status_code == 200
    db.expire_all()
    remaining = set(db.scalars(select(RevokedToken.jti)))
    assert "old-1" not in remaining and "old-2" not in remaining
    assert "still-valid" in remaining
    assert len(remaining) == 2  # still-valid + the token just revoked


def test_logout_is_audited_without_the_token(secure):
    http, db = secure["http"], secure["db"]
    login = http.post("/auth/login", json={
        "username": "supervisor-e2e", "password": "e2e-staff-password-1234",
    }).json()
    token = login["access_token"]
    assert http.post("/auth/logout", headers={"Authorization": f"Bearer {token}"}).status_code == 200
    user = db.scalar(select(User).where(User.username == "supervisor-e2e"))
    event = db.scalar(select(AuditEvent).where(AuditEvent.event_type == "staff_logout"))
    assert event.actor_id == user.id and event.subject_id is None
    jti = db.scalar(select(RevokedToken.jti))
    fields = " ".join(value or "" for value in (event.actor_id, event.subject_id, event.detail))
    assert jti not in fields and token not in fields
    assert verify_stored_chain(db)["valid"] is True


def test_empty_revocation_table_blocks_nothing(secure):
    http, db = secure["http"], secure["db"]
    assert db.query(RevokedToken).count() == 0
    for username, path in (("agent-e2e", "/clients"), ("auditor-e2e", "/audit/events")):
        headers = _login(http, username)
        assert http.get(path, headers=headers).status_code == 200
        assert http.get("/auth/me", headers=headers).status_code == 200
