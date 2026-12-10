"""Optional CORS for a portal served from another origin (E2-1).

Without ``CORS_ORIGINS`` nothing is installed (default: same-origin through
nginx or the Vite proxy). Only staff headers are allowed: the ATM headers
(``X-ATM-*``) and ``X-Transaction-Signature`` are deliberately absent, so a
browser can never sign as an ATM.
"""

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from backend.app.config import cors_origins

ALLOWED_METHODS = ["GET", "POST", "PUT", "DELETE"]
ALLOWED_HEADERS = ["Authorization", "Content-Type", "X-Supervisor-Approval"]
EXPOSED_HEADERS = ["Retry-After"]


def install_cors(app: FastAPI) -> bool:
    origins = cors_origins()
    if not origins:
        return False
    app.add_middleware(
        CORSMiddleware,
        allow_origins=origins,
        allow_methods=ALLOWED_METHODS,
        allow_headers=ALLOWED_HEADERS,
        expose_headers=EXPOSED_HEADERS,
        allow_credentials=False,
    )
    return True
