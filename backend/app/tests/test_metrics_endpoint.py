"""S-064: GET /metrics serves the current protocol only, not the obsolete legacy results."""

import json
from pathlib import Path

from backend.app.main import app
from backend.app.security_boundary import Actor, get_actor

LEGACY = "legacy_single_modality_olivetti_socofing"
DEGRADED = "degraded_conditions"
FILE = Path(__file__).resolve().parents[3] / "biometrics/evaluation/results/metrics.json"


def test_metrics_endpoint_omits_the_legacy_block_and_keeps_the_protocol(context, monkeypatch):
    monkeypatch.setenv("ENABLE_EVALUATION_METRICS", "1")
    app.dependency_overrides[get_actor] = lambda: Actor(id="admin", role="admin")
    body = context["http"].get("/metrics")
    assert body.status_code == 200
    data = body.json()
    committed = json.loads(FILE.read_text(encoding="utf-8"))
    assert LEGACY in committed, "the legacy data stays in the committed file"
    assert LEGACY not in data and "Olivetti" not in body.text and "SOCOFing" not in body.text
    assert "face" not in data and "fingerprint" not in data
    assert data["status"] == "synthetic_demonstration"
    assert set(data["test_results"]) == {"face", "fingerprint", "fusion"}
    assert data == {k: v for k, v in committed.items() if k not in (LEGACY, DEGRADED)}


def test_metrics_endpoint_does_not_serve_the_degraded_conditions_block(context, monkeypatch):
    """L3 choice: the block stays in the committed file but is filtered out of GET /metrics,
    because the agency Metrics page has no view for it."""
    monkeypatch.setenv("ENABLE_EVALUATION_METRICS", "1")
    app.dependency_overrides[get_actor] = lambda: Actor(id="admin", role="admin")
    body = context["http"].get("/metrics")
    assert body.status_code == 200
    assert DEGRADED in json.loads(FILE.read_text(encoding="utf-8"))
    assert DEGRADED not in body.json() and DEGRADED not in body.text
