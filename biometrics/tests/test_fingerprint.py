from io import BytesIO

import numpy as np
import pytest
from PIL import Image

from biometrics.api import extract_fingerprint_template
from biometrics.errors import InvalidImageError, LowImageQualityError
from biometrics.fingerprint.feature_extraction import (
    deserialize_fingerprint_template,
)
from biometrics.fingerprint.matching import match_fingerprints


def make_fingerprint(seed: int) -> bytes:
    rng = np.random.default_rng(seed)
    yy, xx = np.mgrid[0:128, 0:128]
    phase = xx * 0.22 + yy * 0.12 + rng.normal(0, 0.15, size=(128, 128))
    array = np.clip(128 + 70 * np.sin(phase), 0, 255).astype(np.uint8)
    image = Image.fromarray(array, mode="L")
    output = BytesIO()
    image.save(output, format="PNG")
    return output.getvalue()


def test_fingerprint_template_has_expected_embedding_size():
    template = extract_fingerprint_template(make_fingerprint(3))
    embedding = deserialize_fingerprint_template(template)
    assert embedding.shape == (1024,)


def test_same_fingerprint_has_high_score():
    image = make_fingerprint(4)
    first = extract_fingerprint_template(image)
    second = extract_fingerprint_template(image)
    score = match_fingerprints(
        deserialize_fingerprint_template(first),
        deserialize_fingerprint_template(second),
    )
    assert score > 0.99


def test_invalid_fingerprint_image_is_rejected():
    with pytest.raises(InvalidImageError):
        extract_fingerprint_template(b"not-an-image")


def test_blank_fingerprint_is_rejected():
    blank = Image.fromarray(np.full((128, 128), 128, dtype=np.uint8), mode="L")
    output = BytesIO()
    blank.save(output, format="PNG")
    with pytest.raises(LowImageQualityError):
        extract_fingerprint_template(output.getvalue())
