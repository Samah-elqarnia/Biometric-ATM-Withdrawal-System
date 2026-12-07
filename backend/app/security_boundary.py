"""Fail-closed hooks to be replaced by Student 3's JWT/RBAC and ATM mTLS/signatures.

No HTTP request can claim its own role or ATM identity using a header or form field.
Tests replace the dependencies with trusted simulated actors.
"""

from dataclasses import dataclass

from fastapi import Depends, HTTPException


@dataclass(frozen=True)
class Actor:
    id: str
    role: str


def get_actor() -> Actor:
    raise HTTPException(503, "Staff authentication is not integrated")


def get_atm() -> str:
    raise HTTPException(503, "ATM authentication is not integrated")


def require_agent(actor: Actor = Depends(get_actor)) -> Actor:
    if actor.role not in {"agent", "supervisor"}:
        raise HTTPException(403, "Agent role required")
    return actor


def require_supervisor(actor: Actor = Depends(get_actor)) -> Actor:
    if actor.role != "supervisor":
        raise HTTPException(403, "Supervisor role required")
    return actor


def require_admin(actor: Actor = Depends(get_actor)) -> Actor:
    if actor.role != "admin":
        raise HTTPException(403, "Admin role required")
    return actor


def get_supervisor_approval() -> Actor:
    """A distinct, verified supervisor approval; no self-declared request value."""
    raise HTTPException(503, "Two-person fallback approval is not integrated")
