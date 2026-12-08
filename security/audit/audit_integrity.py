"""Verification of the audit HMAC chain."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Iterable, Mapping

from security.audit.audit_logger import verify_event


@dataclass(frozen=True)
class ChainVerification:
    valid: bool
    checked: int
    broken_event_id: str | None = None
    reason: str = ""

    def as_dict(self) -> dict[str, object]:
        return {
            "valid": self.valid,
            "checked": self.checked,
            "broken_event_id": self.broken_event_id,
            "reason": self.reason,
        }


def verify_chain(key: bytes, events: Iterable[Mapping[str, object]]) -> ChainVerification:
    """``events`` must be ordered oldest first."""
    previous: str | None = None
    checked = 0
    for event in events:
        checked += 1
        if (event.get("previous_hmac") or None) != previous:
            return ChainVerification(
                valid=False,
                checked=checked,
                broken_event_id=str(event.get("id")),
                reason="previous HMAC does not match the preceding event",
            )
        if not verify_event(key, event):
            return ChainVerification(
                valid=False,
                checked=checked,
                broken_event_id=str(event.get("id")),
                reason="event HMAC does not match its content",
            )
        previous = event.get("hmac")  # type: ignore[assignment]
    return ChainVerification(valid=True, checked=checked)
