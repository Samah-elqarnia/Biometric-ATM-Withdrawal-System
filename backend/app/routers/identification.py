"""S-039 / R-081: POST /identify, 1:N identification (privacy-sensitive, off by default).

Disabled unless ``ENABLE_IDENTIFICATION`` is on: the route then answers the same
404 ``not_found`` as an unknown path (the codebase convention for a route that does
not exist for the caller), before any authentication. Enabled, it is reserved to the
supervisor, rate limited per user, never relayed to the ATMs, and answers only a
pseudonym and the fused score, or ``no_match``.
"""

from typing import Annotated

from fastapi import APIRouter, Depends, File, HTTPException, UploadFile
from sqlalchemy import select
from sqlalchemy.orm import Session

from backend.app.config import enable_identification
from backend.app.database.connection import get_db
from backend.app.models import BiometricTemplate, Client, SubjectLink
from backend.app.routers.uploads import read_image
from backend.app.schemas.identification import IdentificationOut
from backend.app.security_boundary import Actor, http_error, require
from backend.app.services.audit_service import record
from backend.app.services.biometric_service import identify
from backend.app.services.template_cipher import TemplateCipher, get_cipher
from security.authorization import Permission
from security.errors import SecurityError
from security.rate_limiting.limiter import RateLimiter

router = APIRouter()

IDENTIFY_MAX_PER_WINDOW = 5
IDENTIFY_WINDOW_SECONDS = 60
IDENTIFY_LIMITER = RateLimiter(
    limit=IDENTIFY_MAX_PER_WINDOW, window_seconds=IDENTIFY_WINDOW_SECONDS)


def _feature_enabled() -> None:
    if not enable_identification():
        raise HTTPException(404, {"code": "not_found", "message": "Route not found"})


@router.post("/identify", response_model=IdentificationOut)
async def identify_subject(
    face_image: Annotated[UploadFile, File()],
    fingerprint_image: Annotated[UploadFile, File()],
    _enabled: None = Depends(_feature_enabled),
    actor: Actor = Depends(require(Permission.IDENTIFY_SUBJECT)),
    db: Session = Depends(get_db),
    cipher: TemplateCipher = Depends(get_cipher),
) -> IdentificationOut:
    try:
        IDENTIFY_LIMITER.hit(f"user:{actor.id}")
    except SecurityError as exc:
        raise http_error(exc) from exc
    face, fingerprint = await read_image(face_image), await read_image(fingerprint_image)
    # No name, CNIE or biometric datum in the journal; only the actor.
    record(db, "identify_attempt", actor_id=actor.id)
    db.commit()
    candidates = list(db.scalars(
        select(BiometricTemplate)
        .join(SubjectLink, SubjectLink.subject_id == BiometricTemplate.subject_id)
        .join(Client, Client.id == SubjectLink.client_id)
        .where(
            BiometricTemplate.status == "active",
            Client.status.notin_(("revoked", "deleted")),
        )
        .order_by(BiometricTemplate.id)
    ))
    found = identify(face, fingerprint, candidates, cipher)
    if found is None:
        # Same answer whatever the gallery size: the number of candidates is not disclosed.
        raise HTTPException(404, {"code": "no_match", "message": "No match"})
    pseudonym, score = found
    # The pseudonym stays in ``detail``: ``subject_id`` of the journal is always a client id.
    record(db, "identify_match", actor_id=actor.id, detail=f"pseudonym={pseudonym}")
    db.commit()
    return IdentificationOut(pseudonym=pseudonym, score=score)
