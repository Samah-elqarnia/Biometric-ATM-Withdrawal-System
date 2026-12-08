"""HMAC-chained audit events.

Each event's HMAC covers its own fields *and* the HMAC of the previous event.
Altering, deleting or reordering a row breaks the chain, and the key never
lives in the database, so an attacker who can write rows still cannot rebuild
a consistent chain.
"""

from __future__ import annotations

import hashlib
import hmac
from datetime import datetime, timezone
from typing import Mapping

from security.errors import IntegrityError

CHAIN_PREFIX = "audit-v1"
MAX_DETAIL_LENGTH = 250


def canonical_event(
    *,
    event_id: str,
    event_type: str,
    actor_id: str | None,
    subject_id: str | None,
    detail: str,
    created_at: datetime,
) -> bytes:
    moment = created_at
    if moment.tzinfo is None:
        moment = moment.replace(tzinfo=timezone.utc)
    fields = [
        CHAIN_PREFIX,
        event_id,
        event_type,
        actor_id or "",
        subject_id or "",
        (detail or "")[:MAX_DETAIL_LENGTH],
        moment.astimezone(timezone.utc).isoformat(),
    ]
    if any("\x1f" in field for field in fields):
        raise IntegrityError("Audit fields cannot contain the separator")
    return "\x1f".join(fields).encode("utf-8")


def sign_event(
    key: bytes,
    *,
    previous_hmac: str | None,
    event_id: str,
    event_type: str,
    actor_id: str | None,
    subject_id: str | None,
    detail: str,
    created_at: datetime,
) -> str:
    body = canonical_event(
        event_id=event_id,
        event_type=event_type,
        actor_id=actor_id,
        subject_id=subject_id,
        detail=detail,
        created_at=created_at,
    )
    message = (previous_hmac or "").encode("utf-8") + b"\x1e" + body
    return hmac.new(key, message, hashlib.sha256).hexdigest()


def verify_event(key: bytes, event: Mapping[str, object]) -> bool:
    expected = sign_event(
        key,
        previous_hmac=event.get("previous_hmac"),  # type: ignore[arg-type]
        event_id=str(event["id"]),
        event_type=str(event["event_type"]),
        actor_id=event.get("actor_id"),  # type: ignore[arg-type]
        subject_id=event.get("subject_id"),  # type: ignore[arg-type]
        detail=str(event.get("detail") or ""),
        created_at=event["created_at"],  # type: ignore[arg-type]
    )
    stored = event.get("hmac")
    if not isinstance(stored, str) or not stored:
        return False
    return hmac.compare_digest(expected, stored)
