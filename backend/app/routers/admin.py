from fastapi import APIRouter, Depends, Request
from sqlalchemy import func, select, text
from sqlalchemy.orm import Session

from backend.app.config import enable_identification
from backend.app.database.connection import get_db
from backend.app.models import BiometricTemplate, Client
from backend.app.security_boundary import Actor, require
from biometrics.config import (
    FACE_THRESHOLD, FINGERPRINT_THRESHOLD, FUSION_THRESHOLD, FUSION_WEIGHT,
)
from biometrics.face.detection import face_detection_mode
from security.authorization import Permission
from security.config import login_max_attempts, login_window_seconds

router = APIRouter()


def _database_status(db: Session) -> str:
    try:
        db.execute(text("SELECT 1"))
        return "ok"
    except Exception:
        return "ko"


def _face_detection() -> str:
    try:
        return face_detection_mode()
    except ValueError:
        return "invalid"


def _count(db: Session, model) -> int:
    try:
        return int(db.scalar(select(func.count()).select_from(model).where(model.status == "active")) or 0)
    except Exception:
        return 0


@router.get("/admin/status")
def admin_status(
    request: Request,
    actor: Actor = Depends(require(Permission.VIEW_CONFIG)),
    db: Session = Depends(get_db),
) -> dict:
    """Read-only technical status: no secret, no personal data, no identifier."""
    return {
        "version": request.app.version,
        "thresholds": {
            "face": FACE_THRESHOLD,
            "fingerprint": FINGERPRINT_THRESHOLD,
            "fusion": FUSION_THRESHOLD,
            "fusion_weight": FUSION_WEIGHT,
        },
        "rate_limits": {
            "login_max_attempts": login_max_attempts(),
            "login_window_seconds": login_window_seconds(),
        },
        "features": {
            "ENABLE_IDENTIFICATION": enable_identification(),
            "FACE_DETECTION": _face_detection(),
        },
        "database": _database_status(db),
        "counts": {
            "active_clients": _count(db, Client),
            "active_templates": _count(db, BiometricTemplate),
        },
    }
