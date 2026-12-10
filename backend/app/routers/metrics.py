import json
from pathlib import Path

from fastapi import APIRouter, Depends, HTTPException

from backend.app.config import metrics_enabled
from backend.app.security_boundary import Actor, require
from security.authorization import Permission

router = APIRouter()
METRICS = Path(__file__).resolve().parents[3] / "biometrics/evaluation/results/metrics.json"
#: Obsolete Olivetti/SOCOFing results kept in the file for history, never served (S-064).
LEGACY_KEY = "legacy_single_modality_olivetti_socofing"


@router.get("/metrics")
def metrics(actor: Actor = Depends(require(Permission.VIEW_METRICS))) -> dict:
    if not metrics_enabled():
        raise HTTPException(404, "Evaluation metrics are unavailable in production")
    report = json.loads(METRICS.read_text(encoding="utf-8"))
    report.pop(LEGACY_KEY, None)
    return report
