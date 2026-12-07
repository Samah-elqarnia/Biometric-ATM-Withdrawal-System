import json
from pathlib import Path

from fastapi import APIRouter, Depends, HTTPException

from backend.app.config import allow_test_cipher
from backend.app.security_boundary import Actor, require_admin

router = APIRouter()
METRICS = Path(__file__).resolve().parents[3] / "biometrics/evaluation/results/metrics.json"


@router.get("/metrics")
def metrics(actor: Actor = Depends(require_admin)) -> dict:
    if not allow_test_cipher():
        raise HTTPException(404, "Evaluation metrics are unavailable in production")
    return json.loads(METRICS.read_text(encoding="utf-8"))
