"""Append-only, HMAC-chained audit trail.

Every event's HMAC covers its own fields and the previous event's HMAC, and the
key is only in the environment. ``record`` is the single write path: services
must not construct ``AuditEvent`` rows directly.
"""

from __future__ import annotations

from datetime import datetime, timezone
from uuid import uuid4

from sqlalchemy import select, text
from sqlalchemy.orm import Session

from backend.app.models import AuditEvent
from security.audit.audit_integrity import verify_chain
from security.audit.audit_logger import MAX_DETAIL_LENGTH, sign_event
from security.config import audit_hmac_key
from security.errors import SecurityError

MAX_PAGE = 200


def _lock_chain(db: Session) -> None:
    """Serialize appends so two events never share a previous HMAC."""
    bind = db.get_bind()
    if bind is not None and bind.dialect.name == "postgresql":
        # One writer at a time: two appends must never share a previous HMAC.
        db.execute(text("LOCK TABLE audit_events IN EXCLUSIVE MODE"))


def record(
    db: Session,
    event_type: str,
    *,
    actor_id: str | None = None,
    subject_id: str | None = None,
    detail: str = "",
) -> AuditEvent:
    """Append one signed event; the caller owns the transaction/commit."""
    try:
        key = audit_hmac_key()
    except SecurityError:
        # No key, no audit: refuse the operation rather than log unsigned rows.
        raise
    _lock_chain(db)
    last = db.scalar(
        select(AuditEvent).order_by(AuditEvent.sequence.desc()).limit(1)
    )
    event = AuditEvent(
        id=str(uuid4()),
        event_type=event_type,
        actor_id=actor_id,
        subject_id=subject_id,
        detail=(detail or "")[:MAX_DETAIL_LENGTH],
        previous_hmac=last.hmac if last else None,
        sequence=(last.sequence + 1) if last else 1,
        created_at=datetime.now(timezone.utc),
    )
    event.hmac = sign_event(
        key,
        previous_hmac=event.previous_hmac,
        event_id=event.id,
        event_type=event.event_type,
        actor_id=event.actor_id,
        subject_id=event.subject_id,
        detail=event.detail,
        created_at=event.created_at,
    )
    db.add(event)
    return event


def events_page(db: Session, *, limit: int = 50, offset: int = 0) -> list[AuditEvent]:
    limit = max(1, min(limit, MAX_PAGE))
    offset = max(0, offset)
    return list(
        db.scalars(
            select(AuditEvent)
            .order_by(AuditEvent.sequence.asc())
            .offset(offset)
            .limit(limit)
        )
    )


def verify_stored_chain(db: Session) -> dict[str, object]:
    rows = db.scalars(select(AuditEvent).order_by(AuditEvent.sequence.asc())).all()
    payload = [
        {
            "id": row.id,
            "event_type": row.event_type,
            "actor_id": row.actor_id,
            "subject_id": row.subject_id,
            "detail": row.detail,
            "previous_hmac": row.previous_hmac,
            "hmac": row.hmac,
            "created_at": row.created_at,
        }
        for row in rows
    ]
    try:
        result = verify_chain(audit_hmac_key(), payload)
    except SecurityError as exc:
        return {"valid": False, "checked": 0, "reason": exc.code}
    return result.as_dict()
