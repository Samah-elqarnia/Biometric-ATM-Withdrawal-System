import json
from io import BytesIO

import numpy as np
import pytest
from PIL import Image

from biometrics.api import extract_fingerprint_template
from biometrics.config import FINGERPRINT_THRESHOLD
from biometrics.errors import (
    FingerprintUnreadableError, InvalidImageError, InvalidTemplateError, LowImageQualityError,
)
from biometrics.fingerprint.quality import assess_fingerprint_quality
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


def test_fingerprint_template_rejects_invalid_vector_and_version():
    template = json.loads(extract_fingerprint_template(make_fingerprint(3)))
    template["model_version"] = "incompatible"
    with pytest.raises(InvalidTemplateError):
        deserialize_fingerprint_template(json.dumps(template).encode())
    template["model_version"] = "fingerprint-demo-v1"
    template["embedding"] = ["not-a-number"] * 1024
    with pytest.raises(InvalidTemplateError):
        deserialize_fingerprint_template(json.dumps(template).encode())


def test_noisy_fingerprint_is_below_demo_threshold():
    enrolled = make_fingerprint(3)
    array = np.asarray(Image.open(BytesIO(enrolled)), dtype=np.int16)
    noise = np.random.default_rng(1).integers(-80, 81, size=array.shape)
    output = BytesIO()
    Image.fromarray(np.clip(array + noise, 0, 255).astype(np.uint8)).save(
        output, format="PNG"
    )
    score = match_fingerprints(
        deserialize_fingerprint_template(extract_fingerprint_template(enrolled)),
        deserialize_fingerprint_template(extract_fingerprint_template(output.getvalue())),
    )
    assert score < FINGERPRINT_THRESHOLD


def _png(array: np.ndarray) -> bytes:
    output = BytesIO()
    Image.fromarray(array.astype(np.uint8), mode="L").save(output, format="PNG")
    return output.getvalue()


def test_smooth_gradient_without_ridges_is_unreadable():
    """Enough contrast to pass the contrast check, but no ridge-like local variation."""
    ramp = np.tile(np.linspace(0, 255, 128), (128, 1))
    with pytest.raises(FingerprintUnreadableError) as raised:
        extract_fingerprint_template(_png(ramp))
    assert raised.value.code == "FINGERPRINT_UNREADABLE"


def test_quality_check_rejects_a_flat_normalised_image_and_accepts_ridges():
    with pytest.raises(FingerprintUnreadableError):
        assess_fingerprint_quality(np.zeros((128, 128), dtype=np.float32))
    ridges = np.sin(np.mgrid[0:128, 0:128][1] * 0.5).astype(np.float32)
    assert assess_fingerprint_quality(ridges) >= 0.08


def test_random_noise_is_not_rejected_known_limit():
    """Known limit (not changed here): the check measures contrast and local gradients,
    not ridge structure, so uniform random noise passes as readable. A ridge-orientation
    check would be needed to refuse it; the 0.08 threshold is intentionally untouched."""
    noise = np.random.default_rng(1).integers(0, 256, (128, 128))
    assert extract_fingerprint_template(_png(noise))
