from typing import Annotated

from fastapi import APIRouter, Depends, File, Form, UploadFile
from sqlalchemy.orm import Session

from backend.app.database.connection import get_db
from backend.app.routers.uploads import read_image
from backend.app.schemas.verification import VerificationOut
from backend.app.security_boundary import get_atm
from backend.app.services.template_cipher import TemplateCipher, get_cipher
from backend.app.services.withdrawal_service import verify_challenge

router = APIRouter()


@router.post("/verify", response_model=VerificationOut)
async def verify_client(
    client_id: Annotated[str, Form()],
    challenge_id: Annotated[str, Form()],
    face_image: Annotated[UploadFile, File()],
    fingerprint_image: Annotated[UploadFile, File()],
    db: Session = Depends(get_db),
    atm_id: str = Depends(get_atm),
    cipher: TemplateCipher = Depends(get_cipher),
) -> VerificationOut:
    verification_id, decision, totp_required = verify_challenge(
        db, challenge_id, client_id, atm_id,
        await read_image(face_image), await read_image(fingerprint_image), cipher,
    )
    return VerificationOut(
        verification_id=verification_id or None, decision=decision,
        totp_required=totp_required,
    )
