"""E3-3: login limiters count only FAILED logins and send Retry-After on 429."""

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select

from backend.app.main import app
from backend.app.models import AuditEvent
from backend.app.routers import auth
from backend.app.services.audit_service import verify_stored_chain
from backend.app.tests.test_security_flow import PASSWORD, secure  # noqa: F401 - fixture
from security.config import login_max_attempts, login_window_seconds
from security.rate_limiting.limiter import RateLimiter

WINDOW = login_window_seconds()
MAX = login_max_attempts()


@pytest.fixture
def clock(monkeypatch):
    """Fresh login limiters driven by a fake clock (no state leaks between tests)."""
    now = [1000.0]
    monkeypatch.setattr(auth, "LOGIN_LIMITER", RateLimiter(
        limit=MAX, window_seconds=WINDOW, clock=lambda: now[0],
    ))
    monkeypatch.setattr(auth, "LOGIN_IP_LIMITER", RateLimiter(
        limit=MAX * 4, window_seconds=WINDOW, clock=lambda: now[0],
    ))
    return now


def _login(http, username="agent-e2e", password=PASSWORD):
    return http.post("/auth/login", json={"username": username, "password": password})


def _events(db, event_type):
    return list(db.scalars(select(AuditEvent).where(AuditEvent.event_type == event_type)))


def test_many_successful_logins_from_one_ip_are_never_limited(secure, clock):
    http = secure["http"]
    for _ in range(25):
        assert _login(http).status_code == 200
    assert len(_events(secure["db"], "staff_login")) == 25
    assert _events(secure["db"], "staff_login_blocked") == []


def test_failures_then_429_with_retry_after(secure, clock):
    http, db = secure["http"], secure["db"]
    for _ in range(MAX):
        response = _login(http, password="wrong-password")
        assert response.status_code == 401
        assert response.json()["detail"]["code"] == "authentication_failed"
    clock[0] += 10
    # Blocked now, even with the right password.
    response = _login(http)
    assert response.status_code == 429
    assert response.json()["detail"]["code"] == "rate_limited"
    assert set(response.json()["detail"]) == {"code", "message"}
    assert int(response.headers["retry-after"]) == WINDOW - 10
    assert len(_events(db, "staff_login_failed")) == MAX
    assert len(_events(db, "staff_login_blocked")) == 1
    assert verify_stored_chain(db)["valid"] is True


def test_block_lifts_after_the_window(secure, clock):
    http = secure["http"]
    for _ in range(MAX):
        _login(http, password="wrong-password")
    assert _login(http).status_code == 429
    clock[0] += WINDOW
    assert _login(http).status_code == 200


def test_success_resets_the_account_but_only_refunds_the_ip(secure, clock):
    http = secure["http"]
    for _ in range(MAX - 1):
        assert _login(http, password="wrong-password").status_code == 401
    assert _login(http).status_code == 200
    assert auth.LOGIN_LIMITER.attempts("user:agent-e2e") == 0
    # The IP keeps its failures: only the successful request's unit is refunded.
    assert auth.LOGIN_IP_LIMITER.attempts("ip:testclient") == MAX - 1
    for _ in range(MAX - 1):
        assert _login(http, password="wrong-password").status_code == 401
    assert _login(http).status_code == 200
    assert auth.LOGIN_IP_LIMITER.attempts("ip:testclient") == 2 * (MAX - 1)


def test_successes_cannot_clear_ip_failures_password_spraying(secure, clock):
    """One valid account must not let an IP spray passwords over many accounts."""
    http = secure["http"]
    for index in range(MAX * 4):
        if index:
            assert _login(http, username="admin-e2e").status_code == 200  # interleaved success
        assert _login(http, username=f"victim-{index}").status_code == 401
    # 20 failures from this IP: the 21st attempt is refused, successes did not clear them.
    response = _login(http, username="victim-last")
    assert response.status_code == 429
    assert int(response.headers["retry-after"]) > 0
    # Even the valid account is now refused from this IP until the window ends.
    assert _login(http, username="admin-e2e").status_code == 429
    clock[0] += WINDOW
    assert _login(http, username="admin-e2e").status_code == 200


def test_blocked_account_does_not_consume_the_ip_budget(secure, clock):
    http = secure["http"]
    for _ in range(MAX):
        _login(http, password="wrong-password")
    for _ in range(10):
        assert _login(http).status_code == 429  # account blocked
    # Refused before any password check: the IP unit was refunded.
    assert auth.LOGIN_IP_LIMITER.attempts("ip:testclient") == MAX


def test_unknown_user_and_inactive_account_count_as_failures(secure, clock):
    http, db = secure["http"], secure["db"]
    assert _login(http, username="nobody").status_code == 401
    user = db.scalar(select(auth.User).where(auth.User.username == "supervisor-e2e"))
    user.status = "disabled"
    db.commit()
    assert _login(http, username="supervisor-e2e").status_code == 401
    assert auth.LOGIN_LIMITER.attempts("user:nobody") == 1
    assert auth.LOGIN_LIMITER.attempts("user:supervisor-e2e") == 1
    assert auth.LOGIN_IP_LIMITER.attempts("ip:testclient") == 2


def test_failures_on_user_a_do_not_block_user_b_from_another_ip(secure, clock):
    http = secure["http"]
    for _ in range(MAX):
        _login(http, username="agent-e2e", password="wrong-password")
    assert _login(http, username="agent-e2e").status_code == 429
    with TestClient(app, client=("10.0.0.2", 50000)) as other:
        assert _login(other, username="admin-e2e").status_code == 200
        # User A stays blocked whatever the IP.
        assert _login(other, username="agent-e2e").status_code == 429


def test_ip_limit_counts_failures_across_users(secure, clock):
    http = secure["http"]
    for index in range(MAX * 4):
        assert _login(http, username=f"guess-{index}").status_code == 401
    response = _login(http, username="admin-e2e")
    assert response.status_code == 429
    assert int(response.headers["retry-after"]) > 0
    with TestClient(app, client=("10.0.0.3", 50000)) as other:
        assert _login(other, username="admin-e2e").status_code == 200


def test_concurrent_wrong_passwords_get_at_most_the_budget(tmp_path, monkeypatch, clock):
    """Reservation is atomic: simultaneous guesses cannot all pass (race fixed)."""
    import time
    from concurrent.futures import ThreadPoolExecutor

    from sqlalchemy import create_engine
    from sqlalchemy.orm import Session

    from backend.app.database.base import Base
    from backend.app.database.connection import get_db
    from backend.app.models import User
    from security.authentication.password_hashing import hash_password

    engine = create_engine(
        f"sqlite:///{tmp_path / 'race.db'}",
        connect_args={"check_same_thread": False, "timeout": 30},
    )
    Base.metadata.create_all(engine)
    with Session(engine) as db:
        db.add(User(username="race-user", role="supervisor", password_hash=hash_password(PASSWORD)))
        db.commit()

    def per_request_session():
        with Session(engine) as db:
            yield db

    real_verify = auth.verify_credentials

    def slow_verify(*args, **kwargs):
        time.sleep(0.3)  # widen the window Argon2 opens between reservation and result
        return real_verify(*args, **kwargs)

    monkeypatch.setattr(auth, "verify_credentials", slow_verify)
    app.dependency_overrides[get_db] = per_request_session
    try:
        with TestClient(app) as http, ThreadPoolExecutor(max_workers=20) as pool:
            codes = list(pool.map(
                lambda _: _login(http, username="race-user", password="wrong").status_code,
                range(20),
            ))
    finally:
        app.dependency_overrides.clear()
        engine.dispose()
    assert codes.count(401) <= MAX
    assert codes.count(401) + codes.count(429) == 20


def test_totp_rate_limit_sends_retry_after(context, monkeypatch):
    monkeypatch.setattr(auth, "TOTP_LIMITER", RateLimiter(limit=5, window_seconds=60))
    http = context["http"]
    for _ in range(5):
        response = http.post("/auth/totp/verify", json={"session_id": "s-1", "code": "000000"})
        assert response.status_code == 404
    response = http.post("/auth/totp/verify", json={"session_id": "s-1", "code": "000000"})
    assert response.status_code == 429
    assert response.json()["detail"]["code"] == "rate_limited"
    assert 1 <= int(response.headers["retry-after"]) <= 60


def test_totp_rate_limit_429_is_audited(context, monkeypatch):
    """E3-9 (journalisation) : le 429 du TOTP laisse un evenement d'audit, sans changer la limite."""
    monkeypatch.setattr(auth, "TOTP_LIMITER", RateLimiter(limit=5, window_seconds=60))
    monkeypatch.setattr(auth, "_TOTP_AUDITED", {})
    http, db = context["http"], context["db"]
    for _ in range(5):
        assert http.post(
            "/auth/totp/verify", json={"session_id": "s-1", "code": "000000"}
        ).status_code == 404
    assert _events(db, "totp_rate_limited") == []
    response = http.post("/auth/totp/verify", json={"session_id": "s-1", "code": "000000"})
    assert response.status_code == 429
    assert response.json()["detail"]["code"] == "rate_limited"
    assert set(response.json()["detail"]) == {"code", "message"}
    events = _events(db, "totp_rate_limited")
    assert len(events) == 1
    assert events[0].detail == "s-1"
    assert verify_stored_chain(db)["valid"] is True
    # Au plus un evenement par session et par fenetre : un flot de requetes ne gonfle pas le journal,
    # et la reponse reste le meme 429.
    again = http.post("/auth/totp/verify", json={"session_id": "s-1", "code": "000000"})
    assert again.status_code == 429
    assert len(_events(db, "totp_rate_limited")) == 1


def test_totp_rate_limit_429_survives_audit_failure(context, monkeypatch):
    """Une ecriture d'audit en echec ne remplace jamais le 429."""
    monkeypatch.setattr(auth, "TOTP_LIMITER", RateLimiter(limit=5, window_seconds=60))
    monkeypatch.setattr(auth, "_TOTP_AUDITED", {})

    def boom(*args, **kwargs):
        raise RuntimeError("audit down")

    monkeypatch.setattr(auth, "record", boom)
    http = context["http"]
    for _ in range(5):
        assert http.post(
            "/auth/totp/verify", json={"session_id": "s-2", "code": "000000"}
        ).status_code == 404
    response = http.post("/auth/totp/verify", json={"session_id": "s-2", "code": "000000"})
    assert response.status_code == 429
    assert response.json()["detail"]["code"] == "rate_limited"


def test_inactive_account_with_right_password_looks_like_wrong_password(secure, clock):
    """B2 : un compte inactif ne se distingue pas d'un mauvais mot de passe pour le client."""
    http, db = secure["http"], secure["db"]
    wrong = _login(http, username="supervisor-e2e", password="wrong-password")
    user = db.scalar(select(auth.User).where(auth.User.username == "supervisor-e2e"))
    user.status = "disabled"
    db.commit()
    inactive = _login(http, username="supervisor-e2e")  # bon mot de passe
    assert inactive.status_code == wrong.status_code == 401
    assert inactive.json() == wrong.json() == {
        "detail": {"code": "authentication_failed", "message": "Invalid credentials"}
    }
    assert inactive.headers["www-authenticate"] == wrong.headers["www-authenticate"]
    # Le journal serveur garde la cause ; rien ne fuit vers le client.
    assert any(e.detail == "inactive" for e in _events(db, "staff_login_failed"))
