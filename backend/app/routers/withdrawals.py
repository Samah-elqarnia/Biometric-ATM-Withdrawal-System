from fastapi import APIRouter, Depends, Header, HTTPException
from sqlalchemy.orm import Session

from backend.app.database.connection import get_db
from backend.app.schemas.verification import ChallengeIn, ChallengeOut
from backend.app.schemas.withdrawal import AlternativeIn, WithdrawalIn, WithdrawalOut
from backend.app.security_boundary import (
    TRANSACTION_SIGNATURE_HEADER,
    Actor,
    SupervisorApproval,
    get_atm,
    get_supervisor_approval,
    require,
    require_matching_approval,
    require_signed_transaction,
)
from backend.app.services.fallback_service import alternative, operation_digest_for
from backend.app.services.withdrawal_service import authorize, create_challenge
from security.authorization import Permission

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
    request: WithdrawalIn,
    signature: str | None = Header(None, alias=TRANSACTION_SIGNATURE_HEADER),
    db: Session = Depends(get_db),
    atm_id: str = Depends(get_atm),
) -> WithdrawalOut:
    require_signed_transaction(
        atm_id=atm_id, signature=signature,
        client_id=request.client_id, account_id=request.account_id,
        amount=request.amount, session_id=request.session_id,
        challenge_id=request.challenge_id, idempotency_key=request.idempotency_key,
    )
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
    actor: Actor = Depends(require(Permission.EXECUTE_ALTERNATIVE)),
    supervisor: SupervisorApproval = Depends(get_supervisor_approval),
) -> WithdrawalOut:
    if actor.role != "agent" or supervisor.role != "supervisor":
        raise HTTPException(403, "Separate agent and supervisor roles required")
    require_matching_approval(
        supervisor,
        operation_digest_for(
            request.client_id, request.account_id, request.amount,
            request.idempotency_key, request.cnie_checked,
        ),
    )
    transaction = alternative(
        db, request.client_id, request.account_id, request.amount,
        request.idempotency_key, actor.id, supervisor.id, request.cnie_checked,
        motif=request.motif, approval_jti=supervisor.jti,
        approval_expires_at=supervisor.expires_at,
    )
    return WithdrawalOut(
        transaction_id=transaction.id, status=transaction.status, amount=transaction.amount,
    )
