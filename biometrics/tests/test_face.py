from io import BytesIO

import numpy as np
import pytest
from PIL import Image

from biometrics.api import extract_face_template
from biometrics.errors import InvalidImageError, LowImageQualityError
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


def test_invalid_face_image_is_rejected():
    with pytest.raises(InvalidImageError):
        extract_face_template(b"not-an-image")


def test_blank_face_image_is_rejected():
    blank = Image.fromarray(np.full((128, 128), 128, dtype=np.uint8), mode="L")
    output = BytesIO()
    blank.save(output, format="PNG")
    with pytest.raises(LowImageQualityError):
        extract_face_template(output.getvalue())
