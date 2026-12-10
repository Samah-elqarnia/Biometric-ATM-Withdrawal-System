from fastapi import FastAPI

from backend.app.config import docs_enabled, persistent_state_enabled
from backend.app.cors import install_cors
from backend.app.raw_body import RawBodyRecorder
from backend.app.errors import install_error_handlers
from backend.app.routers import (
    accounts, admin, audit, auth, clients, enrollment, identification, metrics, templates,
    verification, withdrawals,
)


def create_app(state_session_factory=None) -> FastAPI:
    """Build the application; /docs, /redoc, /openapi.json follow ENABLE_API_DOCS.

    Nonces and rate-limit counters are persisted in the database unless
    ``STATE_STORE=memory``; ``state_session_factory`` overrides the session source.
    """
    if state_session_factory is not None or persistent_state_enabled():
        from backend.app.database.connection import SessionLocal
        from backend.app.services.persistent_state import install_persistent_stores
        install_persistent_stores(state_session_factory or SessionLocal)
    extra = {} if docs_enabled() else {"docs_url": None, "redoc_url": None, "openapi_url": None}
    application = FastAPI(title="Biometric ATM simulated backend", version="0.3.0", **extra)
    install_error_handlers(application)
    install_cors(application)
    application.add_middleware(RawBodyRecorder)
    for router in (
        enrollment.router, verification.router, withdrawals.router, auth.router,
        clients.router, accounts.router, templates.router, audit.router, metrics.router,
        admin.router, identification.router,
    ):
        application.include_router(router)
    return application


app = create_app()
