from collections.abc import Generator

from sqlalchemy import create_engine
from sqlalchemy.orm import Session, sessionmaker

from backend.app.config import database_url


def _connect_args(url: str) -> dict:
    # FastAPI runs sync endpoints in a thread pool; SQLite refuses cross-thread
    # use by default. PostgreSQL needs no such argument.
    if url.startswith("sqlite"):
        return {"check_same_thread": False}
    return {}


engine = create_engine(
    database_url(), pool_pre_ping=True, connect_args=_connect_args(database_url())
)
SessionLocal = sessionmaker(bind=engine, expire_on_commit=False)


def get_db() -> Generator[Session, None, None]:
    with SessionLocal() as session:
        yield session
