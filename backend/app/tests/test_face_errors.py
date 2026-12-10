"""R-057: the explicit face errors reach the API as 422 {"detail": {"code", "message"}}."""

import pytest
from fastapi import HTTPException

from backend.app.errors import normalize_detail
from backend.app.services import biometric_service
from backend.app.services.withdrawal_service import CLIENT_CAPTURE_ERRORS
from biometrics.errors import FaceNotDetectedError, MultipleFacesError


@pytest.mark.parametrize(("error", "code"), [
    (MultipleFacesError("2 faces were detected: exactly one is required"), "MULTIPLE_FACES"),
    (FaceNotDetectedError("No face was detected in the image"), "FACE_NOT_DETECTED"),
])
def test_face_errors_become_422_with_the_normalised_detail(monkeypatch, error, code):
    def refuse(_image):
        raise error

    monkeypatch.setattr(biometric_service, "extract_face_template", refuse)
    with pytest.raises(HTTPException) as caught:
        biometric_service.templates(b"x", b"y", cipher=None, subject_id="s")
    assert caught.value.status_code == 422
    assert normalize_detail(422, caught.value.detail) == {"code": code, "message": str(error)}
    assert code in CLIENT_CAPTURE_ERRORS
