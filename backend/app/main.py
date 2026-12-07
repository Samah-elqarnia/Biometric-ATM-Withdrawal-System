from fastapi import FastAPI

from backend.app.routers import (
    accounts, clients, enrollment, metrics, templates, verification, withdrawals,
)

app = FastAPI(title="Biometric ATM simulated backend", version="0.2.0")
for router in (
    enrollment.router, verification.router, withdrawals.router, clients.router,
    accounts.router, templates.router, metrics.router,
):
    app.include_router(router)
