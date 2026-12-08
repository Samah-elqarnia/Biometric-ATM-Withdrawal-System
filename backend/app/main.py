from fastapi import FastAPI

from backend.app.cors import install_cors
from backend.app.errors import install_error_handlers
from backend.app.routers import (
    accounts, audit, auth, clients, enrollment, metrics, templates, verification,
    withdrawals,
)

app = FastAPI(title="Biometric ATM simulated backend", version="0.3.0")
install_error_handlers(app)
install_cors(app)
for router in (
    enrollment.router, verification.router, withdrawals.router, auth.router,
    clients.router, accounts.router, templates.router, audit.router, metrics.router,
):
    app.include_router(router)
