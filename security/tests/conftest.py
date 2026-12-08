import base64
import json
import os

_KEY = base64.b64encode(b"s" * 32).decode("ascii")

os.environ.setdefault("JWT_SECRET", "unit-jwt-secret-0123456789abcdef0123456789")
os.environ.setdefault("AUDIT_HMAC_KEY", "unit-audit-hmac-key-0123456789abcdef012345")
os.environ.setdefault("SECURITY_HMAC_KEY", "unit-security-hmac-key-0123456789abcdef0123")
os.environ.setdefault("TEMPLATE_ENCRYPTION_KEYS", json.dumps({"v1": _KEY}))
os.environ.setdefault("TEMPLATE_KEY_VERSION", "v1")
