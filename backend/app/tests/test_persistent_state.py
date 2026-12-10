"""Nonces and rate-limit counters survive a backend restart (DB-backed stores)."""

from pathlib import Path

import pytest
from alembic import command
from alembic.config import Config
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, inspect, select, text
from sqlalchemy.orm import sessionmaker

from backend.app import security_boundary
from backend.app.database.base import Base
from backend.app.database.connection import get_db
from backend.app.main import create_app
from backend.app.models import AtmDevice, RateLimitCounter, UsedNonce, User
from backend.app.routers import auth
from backend.app.services.persistent_state import (
    DbNonceStore, DbRateLimiter, install_persistent_stores, purge_expired,
)
from security.authentication.password_hashing import hash_password
from security.errors import RateLimitError

BACKEND = Path(__file__).resolve().parents[2]


def _factory(path):
    engine = create_engine(f"sqlite:///{path}", connect_args={"check_same_thread": False})
    return sessionmaker(bind=engine, expire_on_commit=False), engine


@pytest.fixture
def dbfile(tmp_path):
    path = tmp_path / "state.db"
    factory, engine = _factory(path)
    Base.metadata.create_all(engine)
    engine.dispose()
    return path


@pytest.fixture(autouse=True)
def restore_globals():
    saved = (
        security_boundary.NONCES, auth.LOGIN_LIMITER, auth.LOGIN_IP_LIMITER, auth.TOTP_LIMITER,
    )
    yield
    (security_boundary.NONCES, auth.LOGIN_LIMITER, auth.LOGIN_IP_LIMITER,
     auth.TOTP_LIMITER) = saved


class Clock:
    def __init__(self, now=1_000_000.0):
        self.now = now

    def __call__(self):
        return self.now


def test_nonce_consumed_before_restart_is_refused_after(dbfile):
    factory, _ = _factory(dbfile)
    assert DbNonceStore(factory).consume("atm:1", "nonce-abc") is True
    assert DbNonceStore(factory).consume("atm:1", "nonce-abc") is False  # "restart"
    assert DbNonceStore(factory).consume("atm:2", "nonce-abc") is True  # other scope
    assert DbNonceStore(factory).is_known("atm:1", "nonce-abc")


def test_nonce_is_stored_hashed_only(dbfile):
    factory, _ = _factory(dbfile)
    DbNonceStore(factory).consume("atm:1", "super-secret-nonce")
    with factory() as session:
        row = session.scalars(select(UsedNonce)).one()
    assert "super-secret-nonce" not in (row.nonce_hash + row.scope)
    assert len(row.nonce_hash) == 64


def test_expired_nonce_is_accepted_again_and_purged(dbfile):
    factory, _ = _factory(dbfile)
    clock = Clock()
    store = DbNonceStore(factory, ttl_seconds=10, clock=clock)
    assert store.consume("atm:1", "n1") and not store.consume("atm:1", "n1")
    store.consume("atm:1", "n2")
    clock.now += 11
    assert len(store) == 2
    assert store.purge() == 2
    assert len(store) == 0
    assert store.consume("atm:1", "n1") is True


def test_purge_expired_removes_nonces_and_counters(dbfile):
    factory, _ = _factory(dbfile)
    clock = Clock()
    DbNonceStore(factory, ttl_seconds=10, clock=clock).consume("atm:1", "n")
    DbRateLimiter(factory, name="t", limit=3, window_seconds=10, clock=clock).hit("k")
    clock.now += 11
    with factory() as session:
        assert purge_expired(session, clock.now) == 2
        assert session.scalars(select(UsedNonce)).all() == []
        assert session.scalars(select(RateLimitCounter)).all() == []


def test_write_path_purges_expired_rows(dbfile):
    factory, _ = _factory(dbfile)
    clock = Clock()
    store = DbNonceStore(factory, ttl_seconds=10, clock=clock)
    store.consume("atm:1", "old")
    clock.now += 100  # past the purge interval: the next write purges
    store.consume("atm:1", "new")
    assert len(store) == 1


def test_nonce_store_fails_closed_on_database_error(tmp_path):
    factory, _ = _factory(tmp_path / "empty.db")  # no table: every query errors
    assert DbNonceStore(factory).consume("atm:1", "n") is False


def test_limiter_lockout_survives_restart_and_expires(dbfile):
    factory, _ = _factory(dbfile)
    clock = Clock()

    def limiter():
        return DbRateLimiter(factory, name="login", limit=3, window_seconds=300, clock=clock)

    first = limiter()
    for _ in range(3):
        first.hit("user:alice")
    with pytest.raises(RateLimitError) as raised:
        first.hit("user:alice")
    assert raised.value.retry_after == 300
    second = limiter()  # "restart"
    assert second.attempts("user:alice") == 4
    with pytest.raises(RateLimitError):
        second.check("user:alice")
    assert second.attempts("user:bob") == 0
    clock.now += 301
    assert limiter().attempts("user:alice") == 0
    limiter().check("user:alice")


def test_limiter_keys_are_hashed_and_namespaced(dbfile):
    factory, _ = _factory(dbfile)
    a = DbRateLimiter(factory, name="a", limit=5, window_seconds=60)
    b = DbRateLimiter(factory, name="b", limit=5, window_seconds=60)
    a.hit("ip:203.0.113.9")
    assert b.attempts("ip:203.0.113.9") == 0
    with factory() as session:
        stored = session.scalars(select(RateLimitCounter.key_hash)).all()
    assert len(stored) == 1 and "203.0.113.9" not in stored[0]


def test_limiter_refund_reset_match_in_memory_semantics(dbfile):
    factory, _ = _factory(dbfile)
    clock = Clock()
    limiter = DbRateLimiter(factory, name="l", limit=5, window_seconds=60, clock=clock)
    start = limiter.hit("k")
    limiter.hit("k")
    limiter.refund("k", start + 1)  # a different window: nothing happens
    assert limiter.attempts("k") == 2
    limiter.refund("k", start)
    assert limiter.attempts("k") == 1
    limiter.refund("k")
    limiter.refund("k")  # never below 0
    assert limiter.attempts("k") == 0
    limiter.hit("k")
    limiter.reset("k")
    assert limiter.attempts("k") == 0
    assert limiter.retry_after("k") == 0


def test_login_lockout_survives_app_restart(dbfile):
    factory, _ = _factory(dbfile)
    with factory() as session:
        session.add(User(username="agent", role="agent", password_hash=hash_password("good-password-123")))
        session.commit()

    def boot():
        app = create_app(state_session_factory=factory)

        def override():
            with factory() as session:
                yield session

        app.dependency_overrides[get_db] = override
        return TestClient(app)

    def login(client, password):
        return client.post("/auth/login", json={"username": "agent", "password": password})

    first = boot()
    for _ in range(auth.LOGIN_LIMITER._limit):
        assert login(first, "wrong-password-xx").status_code == 401
    assert login(first, "good-password-123").status_code == 429
    second = boot()  # new app instance, same database file
    refused = login(second, "good-password-123")
    assert refused.status_code == 429
    assert int(refused.headers["Retry-After"]) > 0


def test_atm_nonce_replay_refused_after_restart(dbfile):
    factory, _ = _factory(dbfile)
    install_persistent_stores(factory)
    assert security_boundary.NONCES.consume("atm:x", "n-1", ttl=60) is True
    install_persistent_stores(factory)  # restart
    assert security_boundary.NONCES.consume("atm:x", "n-1", ttl=60) is False


# --- migration 0005 ---------------------------------------------------------

def _alembic(url, monkeypatch):
    monkeypatch.setenv("DATABASE_URL", url)
    config = Config(str(BACKEND / "alembic.ini"))
    config.set_main_option("script_location", str(BACKEND / "alembic"))
    return config


def test_migration_0005_upgrade_and_downgrade(tmp_path, monkeypatch):
    url = f"sqlite:///{tmp_path / 'mig.db'}"
    config = _alembic(url, monkeypatch)
    engine = create_engine(url)
    command.upgrade(config, "0004_revoked_tokens")
    assert "used_nonces" not in inspect(engine).get_table_names()

    command.upgrade(config, "head")
    inspector = inspect(engine)
    assert {"used_nonces", "rate_limit_counters"} <= set(inspector.get_table_names())
    assert inspector.get_pk_constraint("used_nonces")["constrained_columns"] == ["scope", "nonce_hash"]
    assert inspector.get_pk_constraint("rate_limit_counters")["constrained_columns"] == ["key_hash"]
    assert {c["name"] for c in inspector.get_columns("rate_limit_counters")} == {
        "key_hash", "count", "window_start", "expires_at"}
    assert any(i["column_names"] == ["expires_at"] for i in inspector.get_indexes("used_nonces"))
    with engine.begin() as conn:
        assert conn.execute(text("select version_num from alembic_version")).scalar() == "0006_approval_and_model_fixes"

    # The ORM stores work on the migrated schema, including the unique constraint.
    factory = sessionmaker(bind=engine, expire_on_commit=False)
    store = DbNonceStore(factory)
    assert store.consume("atm:1", "n") and not store.consume("atm:1", "n")

    command.downgrade(config, "0004_revoked_tokens")
    names = set(inspect(engine).get_table_names())
    assert not ({"used_nonces", "rate_limit_counters"} & names)
    assert "revoked_tokens" in names
    engine.dispose()
