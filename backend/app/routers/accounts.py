from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from backend.app.database.connection import get_db
from backend.app.security_boundary import Actor, require
from security.authorization import Permission
from backend.app.services.lifecycle_service import account_status

router = APIRouter()


@router.post("/accounts/{account_id}/suspend")
def suspend(
    account_id: str, db: Session = Depends(get_db),
    actor: Actor = Depends(require(Permission.SUSPEND_ACCOUNT)),
) -> dict:
    account_status(db, account_id, "suspended", actor_id=actor.id)
    return {"status": "suspended"}


@router.post("/accounts/{account_id}/reactivate")
def reactivate(
    account_id: str, db: Session = Depends(get_db),
    actor: Actor = Depends(require(Permission.SUSPEND_ACCOUNT)),
) -> dict:
    account_status(db, account_id, "active", actor_id=actor.id)
    return {"status": "active"}
