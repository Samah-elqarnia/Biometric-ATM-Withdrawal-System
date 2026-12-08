"""E2-5: every error has the single shape {"detail": {"code", "message"}}."""

import ast
from pathlib import Path

from fastapi import FastAPI, HTTPException
from fastapi.testclient import TestClient

from backend.app.errors import MESSAGE_CODES, install_error_handlers
from backend.app.main import app
from backend.app.security_boundary import get_actor
from backend.app.tests.test_enrollment import _data, _files


def _shape(response, status, code):
    assert response.status_code == status, response.text
    detail = response.json()["detail"]
    assert isinstance(detail, dict)
    assert detail["code"] == code
    assert isinstance(detail["message"], str) and detail["message"]
    return detail


def test_string_detail_gets_a_stable_code_and_keeps_its_message(context):
    http = context["http"]
    assert http.post("/enroll", data=_data(), files=_files()).status_code == 201
    detail = _shape(http.post("/enroll", data=_data(), files=_files()), 409, "cnie_already_enrolled")
    assert detail == {"code": "cnie_already_enrolled", "message": "CNIE already enrolled"}
    detail = _shape(http.get("/clients/unknown"), 404, "client_not_found")
    assert detail["message"] == "Client not found"
    _shape(http.post("/accounts/unknown/suspend"), 403, "authorization_failed")


def test_structured_detail_is_unchanged_and_headers_kept(context):
    app.dependency_overrides.pop(get_actor)
    response = context["http"].get("/clients")
    detail = _shape(response, 401, "authentication_failed")
    assert set(detail) == {"code", "message"}
    assert response.headers["www-authenticate"] == "Bearer"


def test_validation_error_never_echoes_the_submitted_value(context):
    http = context["http"]
    secret_like = "SUBMITTED-VALUE-0123456789"
    response = http.get("/clients", params={"limit": secret_like})
    detail = _shape(response, 422, "validation_error")
    assert detail["message"] == "Invalid request"
    assert detail["errors"] and all(set(e) == {"loc", "msg", "type"} for e in detail["errors"])
    assert detail["errors"][0]["loc"] == ["query", "limit"]
    assert secret_like not in response.text
    assert "input" not in response.text
    # JSON body validation, same shape.
    response = http.post("/auth/challenge", json={"identifier": secret_like * 3, "amount": "-1"})
    detail = _shape(response, 422, "validation_error")
    assert secret_like not in response.text
    assert {tuple(e["loc"]) for e in detail["errors"]} == {
        ("body", "identifier"), ("body", "amount"),
    }


def test_unknown_route_and_wrong_method(context):
    http = context["http"]
    detail = _shape(http.get("/no-such-route"), 404, "not_found")
    assert detail["message"] == "Not Found"
    response = http.delete("/clients")
    _shape(response, 405, "method_not_allowed")
    assert response.headers["allow"] == "GET"


def test_retry_after_and_unknown_messages_and_server_errors():
    demo = FastAPI()
    install_error_handlers(demo)

    @demo.get("/limited")
    def limited():
        raise HTTPException(429, "Slow down", headers={"Retry-After": "30"})

    @demo.get("/unmapped")
    def unmapped():
        raise HTTPException(409, "Something new")

    @demo.get("/boom")
    def boom():
        raise RuntimeError("internal secret detail")

    with TestClient(demo, raise_server_exceptions=False) as http:
        response = http.get("/limited")
        _shape(response, 429, "rate_limited")
        assert response.headers["retry-after"] == "30"
        assert _shape(http.get("/unmapped"), 409, "conflict")["message"] == "Something new"
        response = http.get("/boom")
        _shape(response, 500, "internal_error")
        assert "internal secret detail" not in response.text


def _http_exception_details(root: Path):
    """Yield (location, detail AST node) for every HTTPException(...) call."""
    for path in sorted(root.rglob("*.py")):
        if "tests" in path.parts:
            continue
        tree = ast.parse(path.read_text(encoding="utf-8"), filename=str(path))
        for node in ast.walk(tree):
            if not isinstance(node, ast.Call):
                continue
            func = node.func
            name = func.id if isinstance(func, ast.Name) else getattr(func, "attr", None)
            if name != "HTTPException":
                continue
            detail = next((k.value for k in node.keywords if k.arg == "detail"), None)
            if detail is None and len(node.args) > 1:
                detail = node.args[1]
            yield f"{path.relative_to(root.parent.parent)}:{node.lineno}", detail


def _is_structured(detail) -> bool:
    """A {"code": ..., "message": ...} literal, or SecurityError.as_detail()."""
    if isinstance(detail, ast.Dict):
        keys = {k.value for k in detail.keys if isinstance(k, ast.Constant)}
        return {"code", "message"} <= keys
    return (
        isinstance(detail, ast.Call) and isinstance(detail.func, ast.Attribute)
        and detail.func.attr == "as_detail"
    )


def test_every_backend_error_detail_has_a_specific_code():
    """Every HTTPException detail is a mapped literal string or a {code, message}.

    An f-string, a variable or a missing detail cannot be mapped to a stable
    code: the test fails and names the place so it can be fixed.
    """
    root = Path(__file__).resolve().parents[1]
    found = list(_http_exception_details(root))
    assert len(found) > 30, "the scan found too little: analysis out of date"
    unmapped, not_literal = [], []
    for where, detail in found:
        if isinstance(detail, ast.Constant) and isinstance(detail.value, str):
            if detail.value not in MESSAGE_CODES:
                unmapped.append(f"{where}: {detail.value!r}")
        elif not _is_structured(detail):
            not_literal.append(f"{where}: {ast.dump(detail) if detail else 'no detail'}")
    assert not unmapped, f"add these messages to MESSAGE_CODES: {unmapped}"
    assert not not_literal, f"use a literal message or {{code, message}}: {not_literal}"


def test_analysis_flags_fstrings_and_variables(tmp_path):
    package = tmp_path / "app"
    package.mkdir()
    (package / "bad.py").write_text(
        'raise HTTPException(409, f"Taken {x}")\n'
        "raise HTTPException(404, detail=message)\n"
        'raise HTTPException(409, "CNIE already enrolled")\n'
        'raise HTTPException(403, {"code": "x", "message": "y"})\n',
        encoding="utf-8",
    )
    kinds = [
        type(detail).__name__ for _, detail in _http_exception_details(package)
        if not (isinstance(detail, ast.Constant) or _is_structured(detail))
    ]
    assert sorted(kinds) == ["JoinedStr", "Name"]


def test_openapi_describes_the_real_422_shape():
    schemas = app.openapi()["components"]["schemas"]
    detail = schemas["HTTPValidationError"]["properties"]["detail"]
    assert detail["type"] == "object"
    assert set(detail["properties"]) == {"code", "message", "errors"}
    assert set(schemas["ValidationError"]["properties"]) == {"loc", "msg", "type"}
