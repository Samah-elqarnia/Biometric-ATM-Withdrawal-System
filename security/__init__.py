"""Security and digital-trust package for the biometric ATM project.

Modules are framework agnostic: they raise the typed errors of
:mod:`security.errors` and the FastAPI layer maps them to HTTP codes in
``backend/app/security_boundary.py``. Secrets are only ever read from the
environment (see :mod:`security.config`).
"""

__all__ = ["errors"]
