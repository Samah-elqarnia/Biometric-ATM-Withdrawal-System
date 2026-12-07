from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import select
from sqlalchemy.orm import Session

from backend.app.database.connection import get_db
from backend.app.models import Client
from backend.app.schemas.client import ClientOut
from backend.app.security_boundary import Actor, require_agent

router = APIRouter()


@router.get("/clients", response_model=list[ClientOut])
def clients(
    db: Session = Depends(get_db), actor: Actor = Depends(require_agent),
) -> list[Client]:
    return list(db.scalars(select(Client).order_by(Client.created_at.desc())))


@router.get("/clients/{client_id}", response_model=ClientOut)
def client(
    client_id: str, db: Session = Depends(get_db), actor: Actor = Depends(require_agent),
) -> Client:
    value = db.get(Client, client_id)
    if not value:
        raise HTTPException(404, "Client not found")
    return value
