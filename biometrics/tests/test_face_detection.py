"""R-057 / R-036: opt-in face detection (FACE_DETECTION=required), Haar cascade of OpenCV.

Synthetic textures are NOT faces, so a real detector finds nothing in them: the demo and
the evaluation therefore run with FACE_DETECTION=off (default). Real-photo cases use
scikit-image's public-domain `astronaut()` (one real face) and other bundled photos; they
are skipped, with the reason, when scikit-image or OpenCV is unavailable.
"""

from io import BytesIO

import numpy as np
import pytest
from PIL import Image

from biometrics.api import extract_face_template
from biometrics.errors import (
    BiometricError, FaceNotDetectedError, MultipleFacesError,
)
from biometrics.evaluation.experiments import generate_capture
from biometrics.face.detection import face_detection_mode
from biometrics.face.feature_extraction import extract_face_embedding
from biometrics.face.matching import match_embeddings

cv2 = pytest.importorskip("cv2", reason="opencv-python-headless is not installed")
skimage_data = pytest.importorskip(
    "skimage.data", reason="scikit-image (test-only dependency) is not installed"
)

# Known region of data.astronaut() holding the face (found by eye, with margin).
FACE_REGION = (slice(30, 190), slice(140, 300))


def png(array: np.ndarray) -> bytes:
    output = BytesIO()
    Image.fromarray(array).save(output, format="PNG")
    return output.getvalue()


def gray(image: np.ndarray) -> np.ndarray:
    return image if image.ndim == 2 else cv2.cvtColor(image[..., :3], cv2.COLOR_RGB2GRAY)


@pytest.fixture
def required(monkeypatch):
    monkeypatch.setenv("FACE_DETECTION", "required")


@pytest.fixture(scope="module")
def astronaut() -> np.ndarray:
    return gray(skimage_data.astronaut())


def test_default_mode_is_off_and_invalid_mode_is_refused(monkeypatch):
    monkeypatch.delenv("FACE_DETECTION", raising=False)
    assert face_detection_mode() == "off"
    monkeypatch.setenv("FACE_DETECTION", " Required ")
    assert face_detection_mode() == "required"
    monkeypatch.setenv("FACE_DETECTION", "maybe")
    with pytest.raises(ValueError):
        face_detection_mode()


def test_synthetic_textures_pass_when_detection_is_off(monkeypatch):
    monkeypatch.setenv("FACE_DETECTION", "off")
    assert extract_face_embedding(generate_capture(100, 1000, "face")).shape == (5540,)


def test_synthetic_textures_have_no_face_when_detection_is_required(required):
    """Honest consequence of synthetic data: every texture of the evaluation set is refused."""
    for identity in range(100, 140):
        with pytest.raises(FaceNotDetectedError):
            extract_face_template(generate_capture(identity, 1000 + identity, "face"))


def test_the_explicit_errors_are_distinct_biometric_errors():
    assert issubclass(MultipleFacesError, BiometricError)
    assert MultipleFacesError.code == "MULTIPLE_FACES"
    assert FaceNotDetectedError.code == "FACE_NOT_DETECTED"
    assert not issubclass(MultipleFacesError, FaceNotDetectedError)


def test_exactly_one_real_face_is_accepted(required, astronaut):
    template = extract_face_template(png(astronaut))
    assert b'"model_version":"face-lbphog-v1"' in template
    first = extract_face_embedding(png(astronaut))
    assert first.shape == (5540,)
    assert match_embeddings(first, extract_face_embedding(png(astronaut))) > 0.999


def test_a_color_photo_is_handled_like_its_grayscale(required):
    rgb = skimage_data.astronaut()
    assert extract_face_embedding(png(rgb)).shape == (5540,)


def test_two_faces_side_by_side_are_refused(required, astronaut):
    face = astronaut[FACE_REGION]
    two = np.hstack([face, face[:, ::-1]])
    with pytest.raises(MultipleFacesError, match="2 faces"):
        extract_face_template(png(two))


def test_the_single_crop_used_for_the_two_face_case_is_accepted(required, astronaut):
    """Control: the crop itself holds one face, so the refusal above is about the count."""
    assert extract_face_embedding(png(astronaut[FACE_REGION])).shape == (5540,)


def test_a_real_photo_region_without_face_is_refused(required):
    camera = skimage_data.camera()
    for region in (camera[:, 256:], camera[:200, :]):
        with pytest.raises(FaceNotDetectedError):
            extract_face_template(png(region))


# Measured on the 17 non-face images bundled with scikit-image 0.26: 15 give no face. `moon`
# (1 face) and `coins` (3 faces) are Haar FALSE POSITIVES, so they are not listed here:
# the detector is not reliable on arbitrary content (see docs/demo.md, "Détection de visage").
@pytest.mark.parametrize("name", ["brick", "grass", "gravel", "coffee", "chelsea", "rocket",
                                  "page", "clock", "horse"])
def test_other_bundled_non_face_images_are_refused(required, name):
    with pytest.raises(FaceNotDetectedError):
        extract_face_template(png(gray(getattr(skimage_data, name)())))


def test_alignment_levels_a_tilted_face_better_than_crop_only(required, astronaut, monkeypatch):
    """Measured on one photo (rotations of +-10 degrees): alignment brings the descriptor
    closer to the upright one than cropping alone. Not a general accuracy claim."""
    import biometrics.face.detection as detection

    reference = extract_face_embedding(png(astronaut))
    for angle in (-10, 10):
        matrix = cv2.getRotationMatrix2D((226, 113), angle, 1.0)
        tilted = cv2.warpAffine(astronaut, matrix, (512, 512),
                                borderMode=cv2.BORDER_REPLICATE)
        aligned = match_embeddings(reference, extract_face_embedding(png(tilted)))
        with monkeypatch.context() as patch:
            patch.setattr(detection, "_eye_angle", lambda gray, box: None)
            cropped = match_embeddings(reference, extract_face_embedding(png(tilted)))
        assert aligned > cropped, (angle, aligned, cropped)
