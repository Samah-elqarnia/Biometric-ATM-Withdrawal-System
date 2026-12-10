from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy import select
from sqlalchemy.orm import Session

from backend.app.database.connection import get_db
from backend.app.models import Account, BiometricTemplate, Client, SubjectLink, Transaction
from backend.app.schemas.client import (
    ClientOut,
    TransactionOut,
    mask_cnie,
    mask_email,
    mask_phone,
)
from backend.app.security_boundary import Actor, require
from backend.app.services.lifecycle_service import delete_client
from security.authorization import Permission

router = APIRouter()


def _client_rows():
    """Client + account + template summary, one row per client.

    The client -> template link goes through subject_links and stays on the
    server: only the template id and status are selected, never its bytes,
    nonces or the subject_id pseudonym.
    """
    return (
        select(
            Client,
            Account.id.label("account_id"),
            Account.account_number,
            Account.status.label("account_status"),
            Account.balance,
            Account.daily_limit,
            BiometricTemplate.id.label("template_id"),
            BiometricTemplate.status.label("template_status"),
        )
        .outerjoin(Account, Account.client_id == Client.id)
        .outerjoin(SubjectLink, SubjectLink.client_id == Client.id)
        .outerjoin(BiometricTemplate, BiometricTemplate.subject_id == SubjectLink.subject_id)
    )


def _to_out(row, *, masked: bool = False) -> ClientOut:
    """One client row; ``masked`` hides the direct identifiers (P2-001).

    The list hides CNIE, phone and e-mail because the portal does not need
    them; the detail route returns them, for the one client an agent opened.
    """
    values = dict(row._mapping)
    client = values.pop("Client")
    out = ClientOut.model_validate(
        {**ClientOut.model_validate(client).model_dump(), **values}
    )
    if not masked:
        return out
    return out.model_copy(update={
        "cnie": mask_cnie(out.cnie),
        "phone": mask_phone(out.phone),
        "email": mask_email(out.email),
    })


@router.get("/clients", response_model=list[ClientOut])
def clients(
    limit: int | None = Query(None, ge=1, le=200),
    offset: int = Query(0, ge=0),
    db: Session = Depends(get_db), actor: Actor = Depends(require(Permission.VIEW_CLIENTS)),
) -> list[ClientOut]:
    query = _client_rows().order_by(Client.created_at.desc(), Client.id).offset(offset)
    if limit is not None:
        query = query.limit(limit)
    return [_to_out(row, masked=True) for row in db.execute(query)]


@router.get("/clients/{client_id}", response_model=ClientOut)
def client(
    client_id: str, db: Session = Depends(get_db), actor: Actor = Depends(require(Permission.VIEW_CLIENTS)),
) -> ClientOut:
    row = db.execute(_client_rows().where(Client.id == client_id)).first()
    if not row:
        raise HTTPException(404, "Client not found")
    return _to_out(row)


@router.get("/clients/{client_id}/transactions", response_model=list[TransactionOut])
def client_transactions(
    client_id: str,
    limit: int = Query(50, ge=1, le=200),
    offset: int = Query(0, ge=0),
    db: Session = Depends(get_db), actor: Actor = Depends(require(Permission.VIEW_CLIENTS)),
) -> list[Transaction]:
    if not db.get(Client, client_id):
        raise HTTPException(404, "Client not found")
    return list(db.scalars(
        select(Transaction)
        .join(Account, Account.id == Transaction.account_id)
        .where(Account.client_id == client_id)
        .order_by(Transaction.created_at.desc(), Transaction.id.desc())
        .offset(offset).limit(limit)
    ))


@router.delete("/clients/{client_id}")
def remove_client(
    client_id: str, db: Session = Depends(get_db),
    actor: Actor = Depends(require(Permission.MANAGE_TEMPLATES)),
) -> dict:
    """Delete a client (supervisor): same permission as revoking a template."""
    delete_client(db, client_id, actor_id=actor.id)
    return {"status": "deleted"}
