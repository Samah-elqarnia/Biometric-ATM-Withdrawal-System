from fastapi import APIRouter, Depends, Query
from sqlalchemy.orm import Session

from backend.app.database.connection import get_db
from backend.app.schemas.security import AuditEventOut
from backend.app.security_boundary import Actor, require
from security.authorization import Permission
from backend.app.services.audit_service import events_page, verify_stored_chain
from security.config import audit_hmac_key

router = APIRouter()


@router.get("/audit/events", response_model=list[AuditEventOut])
def events(
    limit: int = Query(50, ge=1, le=200),
    offset: int = Query(0, ge=0),
    db: Session = Depends(get_db),
    actor: Actor = Depends(require(Permission.VIEW_AUDIT)),
) -> list[AuditEventOut]:
    return [AuditEventOut.model_validate(row) for row in events_page(db, limit=limit, offset=offset)]


@router.get("/audit/integrity")
def integrity(
    db: Session = Depends(get_db), actor: Actor = Depends(require(Permission.VIEW_AUDIT)),
) -> dict:
    # A missing AUDIT_HMAC_KEY is a server misconfiguration (503
    # security_misconfigured, G9 retouch), not a report saying the chain is broken.
    audit_hmac_key()
    return verify_stored_chain(db)
