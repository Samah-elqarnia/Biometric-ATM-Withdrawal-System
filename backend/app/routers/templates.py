from typing import Annotated

from fastapi import APIRouter, Depends, File, UploadFile
from sqlalchemy.orm import Session

from backend.app.database.connection import get_db
from backend.app.routers.uploads import read_image
from backend.app.security_boundary import Actor, require
from security.authorization import Permission
from backend.app.services.lifecycle_service import revoke_template, update_template
from backend.app.services.template_cipher import TemplateCipher, get_cipher

router = APIRouter()


@router.put("/templates/{template_id}")
async def update(
    template_id: str,
    face_image: Annotated[UploadFile, File()],
    fingerprint_image: Annotated[UploadFile, File()],
    db: Session = Depends(get_db),
    actor: Actor = Depends(require(Permission.MANAGE_TEMPLATES)),
    cipher: TemplateCipher = Depends(get_cipher),
) -> dict:
    update_template(
        db, template_id, await read_image(face_image),
        await read_image(fingerprint_image), cipher, actor_id=actor.id,
    )
    return {"status": "updated"}


@router.delete("/templates/{template_id}")
def revoke(
    template_id: str, db: Session = Depends(get_db),
    actor: Actor = Depends(require(Permission.MANAGE_TEMPLATES)),
) -> dict:
    revoke_template(db, template_id, actor_id=actor.id)
    return {"status": "revoked"}
