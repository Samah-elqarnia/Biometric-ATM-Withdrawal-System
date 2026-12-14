"""One error format for the whole API (E2-5).

Every error body is ``{"detail": {"code": "...", "message": "..."}}``:

* ``HTTPException`` with a string detail: the message is kept as is and a
  stable, machine-readable ``code`` is derived from it (table below, with a
  per-status fallback). Status code and headers (``WWW-Authenticate``,
  ``Allow``, ``Retry-After``...) are preserved.
* ``HTTPException`` whose detail already is ``{"code", "message"}``: unchanged.
* Request validation (422): ``code="validation_error"`` plus
  ``errors=[{loc, msg, type}]``. Pydantic's ``input`` (the submitted value) and
  ``ctx`` are deliberately dropped so nothing submitted is echoed back.
* Starlette's own 404 (unknown route) and 405 (wrong method) follow the same
  format, and so does an unexpected server error (500).
* A ``SecurityError`` that escapes a route (E3-7), typically a missing key
  (``SecurityConfigurationError``): the status it carries (503) and its
  ``as_detail()``, which never names the missing variable. The real reason is
  logged server-side only.

Success responses are not touched.
"""

import logging

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from starlette.exceptions import HTTPException as StarletteHTTPException

from security.errors import SecurityConfigurationError, SecurityError

logger = logging.getLogger(__name__)

# Biometric capture errors (INVALID_IMAGE, LOW_IMAGE_QUALITY, FACE_NOT_DETECTED,
# MULTIPLE_FACES, FINGERPRINT_UNREADABLE...) are raised as 422 with an already built
# {"code", "message"} detail (biometric_service), so they pass through normalize_detail
# unchanged and need no entry in the string table below.

#: Known string messages -> stable code. Unknown messages fall back on STATUS_CODES.
MESSAGE_CODES = {
    # Clients, enrollment, uploads
    "Client not found": "client_not_found",
    "Active client not found": "client_not_found",
    "Client is not active": "client_not_active",
    "Explicit consent is required": "consent_required",
    "CNIE is required": "cnie_required",
    "CNIE already enrolled": "cnie_already_enrolled",
    "Image exceeds 10 MB": "image_too_large",
    "Empty image": "empty_image",
    # Accounts, templates, lifecycle
    "Account not found": "account_not_found",
    "Client or account is not active": "account_not_active",
    "Revoked client cannot be reactivated": "client_revoked",
    "Active template not found": "template_not_found",
    "No active biometric template": "no_active_template",
    # Challenge, verification session, ATM
    "Challenge not found": "challenge_not_found",
    "ATM is not active": "atm_not_active",
    "Challenge binding mismatch": "challenge_binding_mismatch",
    "Challenge expired or already used": "challenge_used_or_expired",
    "Challenge or session already used": "challenge_used_or_expired",
    "Challenge or session expired": "challenge_used_or_expired",
    "Verification session not found": "session_not_found",
    "Verification session expired or already used": "session_used_or_expired",
    "No second factor enrolled for this client": "totp_not_enrolled",
    # Withdrawals
    "Amount must be positive": "invalid_amount",
    "Amount must be positive with at most two decimals": "invalid_amount",
    "Insufficient balance": "insufficient_balance",
    "Daily limit exceeded": "daily_limit_exceeded",
    "Idempotency key reused": "idempotency_key_reused",
    "Idempotency key reused for a different withdrawal": "idempotency_key_reused",
    "Transaction binding mismatch": "transaction_binding_mismatch",
    "Transaction already executed": "transaction_already_executed",
    "CNIE check and distinct supervisor approval required": "supervisor_approval_required",
    "Separate agent and supervisor roles required": "separate_roles_required",
    # Misc
    "Evaluation metrics are unavailable in production": "metrics_unavailable",
    "Real evaluation metrics are not published": "metrics_not_published",
    # Starlette defaults (unknown route, wrong method)
    "Not Found": "not_found",
    "Method Not Allowed": "method_not_allowed",
}

#: Generic code per HTTP status, used when the message is not in MESSAGE_CODES.
STATUS_CODES = {
    400: "bad_request",
    401: "authentication_failed",
    403: "forbidden",
    404: "not_found",
    405: "method_not_allowed",
    409: "conflict",
    413: "payload_too_large",
    415: "unsupported_media_type",
    422: "invalid_request",
    429: "rate_limited",
    500: "internal_error",
    503: "service_unavailable",
}


def error_code(status_code: int, message: str) -> str:
    return MESSAGE_CODES.get(message) or STATUS_CODES.get(status_code, f"http_{status_code}")


def normalize_detail(status_code: int, detail) -> dict:
    """Return ``{"code", "message", ...}`` for any HTTPException detail."""
    if isinstance(detail, dict) and "code" in detail and "message" in detail:
        return detail
    message = detail if isinstance(detail, str) else str(detail or "Error")
    return {"code": error_code(status_code, message), "message": message}


async def http_exception_handler(request: Request, exc: StarletteHTTPException) -> JSONResponse:
    return JSONResponse(
        {"detail": normalize_detail(exc.status_code, exc.detail)},
        status_code=exc.status_code, headers=getattr(exc, "headers", None),
    )


async def validation_exception_handler(
    request: Request, exc: RequestValidationError,
) -> JSONResponse:
    errors = [
        {"loc": list(error.get("loc", ())), "msg": error.get("msg", ""),
         "type": error.get("type", "")}
        for error in exc.errors()
    ]
    return JSONResponse(
        {"detail": {"code": "validation_error", "message": "Invalid request", "errors": errors}},
        status_code=422,
    )


async def security_exception_handler(request: Request, exc: SecurityError) -> JSONResponse:
    if isinstance(exc, SecurityConfigurationError):
        # The variable name is fine in the server log, never in the response.
        logger.error("Security configuration error on %s %s: %s",
                     request.method, request.url.path, exc.message)
    retry_after = getattr(exc, "retry_after", None)
    headers = {"Retry-After": str(retry_after)} if retry_after else None
    return JSONResponse(
        {"detail": exc.as_detail()}, status_code=exc.status_code, headers=headers,
    )


async def unhandled_exception_handler(request: Request, exc: Exception) -> JSONResponse:
    # Starlette still logs the traceback server-side; nothing internal is returned.
    return JSONResponse(
        {"detail": {"code": "internal_error", "message": "Internal server error"}},
        status_code=500,
    )


def _describe_real_422(schema: dict) -> dict:
    """Make the generated 422 schema match validation_exception_handler's body."""
    schemas = schema.get("components", {}).get("schemas", {})
    if "HTTPValidationError" in schemas:
        error = schemas.get("ValidationError", {})
        for leaked in ("input", "ctx"):  # never returned, see validation_exception_handler
            error.get("properties", {}).pop(leaked, None)
        schemas["HTTPValidationError"]["properties"] = {"detail": {
            "type": "object", "title": "Detail",
            "required": ["code", "message", "errors"],
            "properties": {
                "code": {"type": "string", "const": "validation_error", "title": "Code"},
                "message": {"type": "string", "title": "Message"},
                "errors": {
                    "type": "array", "title": "Errors",
                    "items": {"$ref": "#/components/schemas/ValidationError"},
                },
            },
        }}
        schemas["HTTPValidationError"]["required"] = ["detail"]
    return schema


def install_error_handlers(app: FastAPI) -> None:
    app.add_exception_handler(StarletteHTTPException, http_exception_handler)
    app.add_exception_handler(RequestValidationError, validation_exception_handler)
    app.add_exception_handler(SecurityError, security_exception_handler)
    app.add_exception_handler(Exception, unhandled_exception_handler)
    generate = app.openapi

    def openapi() -> dict:
        if app.openapi_schema is None:
            app.openapi_schema = _describe_real_422(generate())
        return app.openapi_schema

    app.openapi = openapi
