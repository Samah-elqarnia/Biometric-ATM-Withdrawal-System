from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session

from backend.app.database.connection import get_db
from backend.app.schemas.verification import ChallengeIn, ChallengeOut
from backend.app.schemas.withdrawal import AlternativeIn, WithdrawalIn, WithdrawalOut
from backend.app.security_boundary import (
    Actor, get_atm, get_supervisor_approval, require_agent,
)
from backend.app.services.fallback_service import alternative
from backend.app.services.withdrawal_service import authorize, create_challenge

router = APIRouter()


@router.post("/auth/challenge", response_model=ChallengeOut)
def challenge_route(
    request: ChallengeIn, db: Session = Depends(get_db), atm_id: str = Depends(get_atm),
) -> ChallengeOut:
    challenge = create_challenge(db, atm_id, request.identifier, request.amount)
    return ChallengeOut(
        challenge_id=challenge.id, nonce=challenge.nonce, client_id=challenge.client_id,
        account_id=challenge.account_id, amount=challenge.amount,
        expires_at=challenge.expires_at,
    )


@router.post("/withdrawals/authorize", response_model=WithdrawalOut)
def withdrawal_route(
    request: WithdrawalIn, db: Session = Depends(get_db), atm_id: str = Depends(get_atm),
) -> WithdrawalOut:
    transaction = authorize(
        db, atm_id, request.session_id, request.challenge_id,
        request.client_id, request.account_id, request.amount, request.idempotency_key,
    )
    return WithdrawalOut(
        transaction_id=transaction.id, status=transaction.status, amount=transaction.amount,
    )


@router.post("/withdrawals/alternative", response_model=WithdrawalOut)
def alternative_route(
    request: AlternativeIn,
    db: Session = Depends(get_db),
    actor: Actor = Depends(require_agent),
    supervisor: Actor = Depends(get_supervisor_approval),
) -> WithdrawalOut:
    if actor.role != "agent" or supervisor.role != "supervisor":
        raise HTTPException(403, "Separate agent and supervisor roles required")
    transaction = alternative(
        db, request.client_id, request.account_id, request.amount,
        request.idempotency_key, actor.id, supervisor.id, request.cnie_checked,
    )
    return WithdrawalOut(
        transaction_id=transaction.id, status=transaction.status, amount=transaction.amount,
    )
