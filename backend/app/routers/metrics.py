import json
from pathlib import Path

from fastapi import APIRouter, Depends, HTTPException

from backend.app.config import metrics_enabled
from backend.app.security_boundary import Actor, require
from security.authorization import Permission

router = APIRouter()
ROOT = Path(__file__).resolve().parents[3]
METRICS = ROOT / "biometrics/evaluation/results/metrics.json"
#: Real per-modality results, published by scripts/evaluate_real_datasets.py --publish.
REAL_METRICS = ROOT / "biometrics/evaluation/results/metrics_real.json"
#: Obsolete Olivetti/SOCOFing results kept in the file for history, never served (S-064).
LEGACY_KEY = "legacy_single_modality_olivetti_socofing"
#: Additive robustness scenario (L3). Kept in the file, not served: the agency Metrics page
#: only renders the protocol keys and has no view for per-level degradation results.
DEGRADED_KEY = "degraded_conditions"


@router.get("/metrics")
def metrics(actor: Actor = Depends(require(Permission.VIEW_METRICS))) -> dict:
    if not metrics_enabled():
        raise HTTPException(404, "Evaluation metrics are unavailable in production")
    report = json.loads(METRICS.read_text(encoding="utf-8"))
    report.pop(LEGACY_KEY, None)
    report.pop(DEGRADED_KEY, None)
    return report


@router.get("/metrics/real")
def real_metrics(actor: Actor = Depends(require(Permission.VIEW_METRICS))) -> dict:
    """Real public-dataset results, one modality per protocol.

    No fusion entry: no public dataset pairs a face and a fingerprint of the same
    person, so the file only carries AND-decision bounds (see fusion.measured).
    """
    if not metrics_enabled():
        raise HTTPException(404, "Evaluation metrics are unavailable in production")
    if not REAL_METRICS.exists():
        raise HTTPException(404, "Real evaluation metrics are not published")
    return json.loads(REAL_METRICS.read_text(encoding="utf-8"))
