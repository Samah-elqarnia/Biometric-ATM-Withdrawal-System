from datetime import datetime, timedelta, timezone

import pytest

from security.audit.audit_integrity import verify_chain
from security.audit.audit_logger import sign_event

KEY = b"a" * 32
START = datetime(2026, 1, 1, tzinfo=timezone.utc)


def _chain(count=3):
    events = []
    previous = None
    for index in range(count):
        event = {
            "id": f"event-{index}",
            "event_type": "withdrawal_withdrawal",
            "actor_id": "agent-1" if index else None,
            "subject_id": "client-1",
            "detail": f"transaction-{index}",
            "created_at": START + timedelta(seconds=index),
            "previous_hmac": previous,
        }
        event["hmac"] = sign_event(
            KEY, previous_hmac=previous, event_id=event["id"],
            event_type=event["event_type"], actor_id=event["actor_id"],
            subject_id=event["subject_id"], detail=event["detail"],
            created_at=event["created_at"],
        )
        previous = event["hmac"]
        events.append(event)
    return events


def test_intact_chain_verifies():
    result = verify_chain(KEY, _chain())
    assert result.valid is True
    assert result.checked == 3
    assert result.broken_event_id is None


def test_modified_event_breaks_the_chain():
    events = _chain()
    events[1]["detail"] = "tampered"
    result = verify_chain(KEY, events)
    assert result.valid is False
    assert result.broken_event_id == "event-1"


def test_deleted_or_reordered_event_breaks_the_chain():
    events = _chain()
    del events[1]
    assert verify_chain(KEY, events).valid is False
    reordered = _chain()
    reordered[1], reordered[2] = reordered[2], reordered[1]
    assert verify_chain(KEY, reordered).valid is False


def test_wrong_key_cannot_verify_the_chain():
    assert verify_chain(b"b" * 32, _chain()).valid is False


def test_missing_hmac_is_refused():
    events = _chain()
    events[0]["hmac"] = None
    assert verify_chain(KEY, events).valid is False


def test_empty_chain_is_trivially_valid():
    assert verify_chain(KEY, []).valid is True
