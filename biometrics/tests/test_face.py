import json
from io import BytesIO

import numpy as np
import pytest
from PIL import Image, ImageEnhance, ImageFilter

from biometrics.api import extract_face_template
from biometrics.config import FACE_TEMPLATE_VERSION, FACE_THRESHOLD, MAX_IMAGE_BYTES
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
    assert embedding.shape == (5540,)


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
    """Synthetic textures (no real faces): every other identity of the evaluation set must
    stay below Tv, enrolled from one capture and probed with another.

    The former version of this test used i.i.d. noise images with different seeds as
    'different faces'. Their LBP histograms are statistically identical (white noise has no
    spatial structure), so the descriptor cannot tell them apart (scores 0.9617-0.9632
    against Tv = 0.9628): they are not identities, and the check now uses the identity
    generator of the evaluation.
    """
    from biometrics.evaluation.experiments import generate_capture

    reference = deserialize_face_template(
        extract_face_template(generate_capture(100, 1000, "face"))
    )
    for identity in range(101, 140):
        other = deserialize_face_template(
            extract_face_template(generate_capture(identity, 1000 + identity, "face"))
        )
        assert match_embeddings(reference, other) < FACE_THRESHOLD, identity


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
    template["model_version"] = FACE_TEMPLATE_VERSION
    template["embedding"][0] = float("nan")
    with pytest.raises(InvalidTemplateError):
        deserialize_face_template(json.dumps(template).encode())


def test_template_of_the_previous_pixel_descriptor_is_rejected():
    """The 32x32 pixel thumbnails (face-demo-v1, 1024 values) must be re-enrolled."""
    assert FACE_TEMPLATE_VERSION == "face-lbphog-v1"
    old = {"type": "face", "model_version": "face-demo-v1", "embedding": [0.5] * 1024}
    with pytest.raises(InvalidTemplateError):
        deserialize_face_template(json.dumps(old).encode())
    # Even relabelled with the new version, a 1024-value embedding has the wrong size.
    old["model_version"] = FACE_TEMPLATE_VERSION
    with pytest.raises(InvalidTemplateError):
        deserialize_face_template(json.dumps(old).encode())


def test_template_round_trip_is_lossless():
    from biometrics.face.feature_extraction import extract_face_embedding

    image = make_image(5)
    direct = extract_face_embedding(image)
    stored = deserialize_face_template(extract_face_template(image))
    assert np.array_equal(direct, stored)
