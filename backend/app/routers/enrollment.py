from typing import Annotated

from fastapi import APIRouter, Depends, File, Form, UploadFile
from sqlalchemy.orm import Session

from backend.app.database.connection import get_db
from backend.app.routers.uploads import read_image
from backend.app.schemas.enrollment import EnrollmentOut
from backend.app.security_boundary import Actor, require
from security.authorization import Permission
from backend.app.services.enrollment_service import enroll
from backend.app.services.template_cipher import TemplateCipher, get_cipher

router = APIRouter()


@router.post("/enroll", response_model=EnrollmentOut, status_code=201)
async def enroll_client(
    first_name: Annotated[str, Form(min_length=1, max_length=100)],
    last_name: Annotated[str, Form(min_length=1, max_length=100)],
    cnie: Annotated[str, Form(min_length=1, max_length=30)],
    phone: Annotated[str, Form(min_length=1, max_length=30)],
    email: Annotated[
        str, Form(min_length=3, max_length=255, pattern=r"^[^@\s]+@[^@\s]+\.[^@\s]+$")
    ],
    consent: Annotated[bool, Form()],
    face_image: Annotated[UploadFile, File()],
    fingerprint_image: Annotated[UploadFile, File()],
    db: Session = Depends(get_db),
    actor: Actor = Depends(require(Permission.ENROLL_CLIENT)),
    cipher: TemplateCipher = Depends(get_cipher),
) -> EnrollmentOut:
    client, totp_uri = enroll(
        db, first_name, last_name, cnie, phone, email, consent,
        await read_image(face_image), await read_image(fingerprint_image),
        cipher, actor_id=actor.id,
    )
    return EnrollmentOut(client_id=client.id, totp_uri=totp_uri)
