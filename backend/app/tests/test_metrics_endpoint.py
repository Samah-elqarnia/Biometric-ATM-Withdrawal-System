"""S-064: GET /metrics serves the current protocol only, not the obsolete legacy results."""

import json
from pathlib import Path

from backend.app.main import app
from backend.app.security_boundary import Actor, get_actor

LEGACY = "legacy_single_modality_olivetti_socofing"
DEGRADED = "degraded_conditions"
ROOT = Path(__file__).resolve().parents[3]
FILE = ROOT / "biometrics/evaluation/results/metrics.json"
REAL_FILE = ROOT / "biometrics/evaluation/results/metrics_real.json"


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


def test_real_metrics_endpoint_serves_the_published_file(context, monkeypatch):
    """GET /metrics/real serves the real per-modality results, unchanged and unfused."""
    monkeypatch.setenv("ENABLE_EVALUATION_METRICS", "1")
    app.dependency_overrides[get_actor] = lambda: Actor(id="admin", role="admin")
    body = context["http"].get("/metrics/real")
    assert body.status_code == 200
    data = body.json()
    assert data == json.loads(REAL_FILE.read_text(encoding="utf-8"))
    assert data["status"] == "real_datasets_single_modality"
    assert set(data["face"]["test"]) >= {"far", "frr", "eer"}
    assert set(data["fingerprint"]["test"]) >= {"far", "frr", "eer"}
    assert data["fusion"]["measured"] is False
    assert "test_results" not in data


def test_real_metrics_endpoint_is_disabled_with_the_same_flag(context, monkeypatch):
    monkeypatch.delenv("ENABLE_EVALUATION_METRICS", raising=False)
    app.dependency_overrides[get_actor] = lambda: Actor(id="admin", role="admin")
    body = context["http"].get("/metrics/real")
    assert body.status_code == 404
    assert body.json()["detail"]["code"] == "metrics_unavailable"
