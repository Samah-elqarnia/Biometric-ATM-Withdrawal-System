from fastapi import FastAPI

from backend.app.config import docs_enabled
from backend.app.cors import install_cors
from backend.app.raw_body import RawBodyRecorder
from backend.app.errors import install_error_handlers
from backend.app.routers import (
    accounts, admin, audit, auth, clients, enrollment, metrics, templates, verification,
    withdrawals,
)


def create_app() -> FastAPI:
    """Build the application; /docs, /redoc, /openapi.json follow ENABLE_API_DOCS."""
    extra = {} if docs_enabled() else {"docs_url": None, "redoc_url": None, "openapi_url": None}
    application = FastAPI(title="Biometric ATM simulated backend", version="0.3.0", **extra)
    install_error_handlers(application)
    install_cors(application)
    application.add_middleware(RawBodyRecorder)
    for router in (
        enrollment.router, verification.router, withdrawals.router, auth.router,
        clients.router, accounts.router, templates.router, audit.router, metrics.router,
        admin.router,
    ):
        application.include_router(router)
    return application


app = create_app()
