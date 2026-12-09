import json
from io import BytesIO

import numpy as np
import pytest
from PIL import Image, ImageEnhance, ImageFilter

from biometrics.api import extract_face_template
from biometrics.config import FACE_THRESHOLD, MAX_IMAGE_BYTES
from biometrics.errors import InvalidImageError, InvalidTemplateError, LowImageQualityError
from biometrics.face.feature_extraction import deserialize_face_template
from biometrics.face.matching import match_embeddings


def make_image(seed: int, contrast: int = 180) -> bytes:
    rng = np.random.default_rng(seed)
    base = rng.integers(20, 20 + contrast, size=(128, 128), dtype=np.uint8)
    image = Image.fromarray(base, mode="L")
    output = BytesIO()
    image.save(output, format="PNG")
    return output.getvalue()


def test_face_template_has_expected_embedding_size():
    template = extract_face_template(make_image(1))
    embedding = deserialize_face_template(template)
    assert embedding.shape == (1024,)


def test_same_face_image_has_high_score():
    image = make_image(7)
    first = extract_face_template(image)
    second = extract_face_template(image)
    score = match_embeddings(
        deserialize_face_template(first),
        deserialize_face_template(second),
    )
    assert score > 0.99


def test_different_face_images_score_below_the_threshold():
    """Synthetic textures (no real faces): another identity must not reach Tv."""
    reference = deserialize_face_template(extract_face_template(make_image(7)))
    for seed in (1, 2, 3, 8, 100):
        other = deserialize_face_template(extract_face_template(make_image(seed)))
        assert match_embeddings(reference, other) < FACE_THRESHOLD, seed


def test_invalid_face_image_is_rejected():
    with pytest.raises(InvalidImageError):
        extract_face_template(b"not-an-image")


def test_blank_face_image_is_rejected():
    blank = Image.fromarray(np.full((128, 128), 128, dtype=np.uint8), mode="L")
    output = BytesIO()
    blank.save(output, format="PNG")
    with pytest.raises(LowImageQualityError):
        extract_face_template(output.getvalue())


def test_contract_rejects_gif_and_oversize_image():
    output = BytesIO()
    Image.open(BytesIO(make_image(1))).save(output, format="GIF")
    with pytest.raises(InvalidImageError):
        extract_face_template(output.getvalue())
    with pytest.raises(InvalidImageError):
        extract_face_template(b"X" * (MAX_IMAGE_BYTES + 1))


def test_blur_and_poor_lighting_are_rejected():
    image = Image.open(BytesIO(make_image(8)))
    for affected in (
        image.filter(ImageFilter.GaussianBlur(16)),
        ImageEnhance.Brightness(image).enhance(0.10),
    ):
        output = BytesIO()
        affected.save(output, format="PNG")
        with pytest.raises(LowImageQualityError):
            extract_face_template(output.getvalue())


def test_face_template_rejects_wrong_version_and_nonfinite_values():
    template = json.loads(extract_face_template(make_image(1)))
    template["model_version"] = "unsupported"
    with pytest.raises(InvalidTemplateError):
        deserialize_face_template(json.dumps(template).encode())
    template["model_version"] = "face-demo-v1"
    template["embedding"][0] = float("nan")
    with pytest.raises(InvalidTemplateError):
        deserialize_face_template(json.dumps(template).encode())
