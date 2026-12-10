import json
from io import BytesIO

import numpy as np
import pytest
from PIL import Image

from biometrics.api import extract_fingerprint_template
from scipy import ndimage

from biometrics.config import FINGERPRINT_TEMPLATE_VERSION, FINGERPRINT_THRESHOLD
from biometrics.evaluation.experiments import generate_capture
from biometrics.fingerprint.enhancement import enhance_ridges, median_filter
from biometrics.fingerprint.feature_extraction import extract_fingerprint_embedding
from biometrics.fingerprint.preprocessing import preprocess_fingerprint
from biometrics.errors import (
    FingerprintUnreadableError, InvalidImageError, InvalidTemplateError, LowImageQualityError,
)
from biometrics.fingerprint.quality import (
    MIN_ORIENTATION_COHERENCE, assess_fingerprint_quality, ridge_quality_metrics,
)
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
    template["model_version"] = "fingerprint-gabor-v1"
    template["embedding"] = ["not-a-number"] * 1024
    with pytest.raises(InvalidTemplateError):
        deserialize_fingerprint_template(json.dumps(template).encode())


def test_noisy_recapture_of_same_ridges_is_still_matched_after_median_and_gabor():
    """Behaviour change (R-039): additive noise on the same ridges used to drop the score
    below the threshold; median filtering and Gabor enhancement now remove most of it."""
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
    assert score >= FINGERPRINT_THRESHOLD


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
    assert assess_fingerprint_quality(ridges) >= MIN_ORIENTATION_COHERENCE


def test_random_noise_is_refused_as_unreadable():
    """R-040: uniform random noise has contrast and gradients but no ridge orientation."""
    for seed in range(20):
        noise = np.random.default_rng(seed).integers(0, 256, (128, 128))
        with pytest.raises(FingerprintUnreadableError) as raised:
            extract_fingerprint_template(_png(noise))
        assert raised.value.code == "FINGERPRINT_UNREADABLE"


def test_gaussian_and_smoothed_noise_are_refused_as_unreadable():
    for seed in range(10):
        rng = np.random.default_rng(seed)
        for sigma in (0, 2, 4):
            field = rng.normal(size=(128, 128))
            if sigma:
                field = ndimage.gaussian_filter(field, sigma)
            field = 128 + 50 * field / field.std()
            with pytest.raises(FingerprintUnreadableError):
                extract_fingerprint_template(_png(field))


def test_smooth_diagonal_and_radial_gradients_are_refused():
    diagonal = np.add.outer(np.arange(128), np.arange(128)) * 255 / 254
    radial = 255 * np.hypot(*(np.mgrid[0:128, 0:128] - 64)) / 90
    for image in (diagonal, radial):
        with pytest.raises(FingerprintUnreadableError):
            extract_fingerprint_template(_png(image))


def test_ridge_pattern_is_accepted_even_with_noise():
    for seed in range(5):
        assert extract_fingerprint_template(make_fingerprint(seed))
    capture = np.asarray(Image.open(BytesIO(generate_capture(101, 1, "fingerprint"))), float)
    noisy = capture + np.random.default_rng(0).normal(0, 30, capture.shape)
    assert extract_fingerprint_template(_png(np.clip(noisy, 0, 255)))


def test_ridge_quality_metrics_separate_ridges_noise_and_gradient():
    ridge = preprocess_fingerprint(generate_capture(101, 1, "fingerprint"))
    noise = preprocess_fingerprint(_png(np.random.default_rng(1).integers(0, 256, (128, 128))))
    ramp = preprocess_fingerprint(_png(np.tile(np.linspace(0, 255, 128), (128, 1))))
    ridge_m, noise_m, ramp_m = (ridge_quality_metrics(x) for x in (ridge, noise, ramp))
    assert ridge_m["orientation_coherence"] > noise_m["orientation_coherence"] + 0.3
    assert ridge_m["band_energy_ratio"] > 10 * ramp_m["band_energy_ratio"]


def test_median_filter_and_gabor_enhancement_are_deterministic():
    image = preprocess_fingerprint(generate_capture(101, 1, "fingerprint"))
    assert np.array_equal(median_filter(image), median_filter(image))
    first, second = enhance_ridges(image), enhance_ridges(image)
    assert first.shape == (128, 128) and np.isfinite(first).all()
    assert np.array_equal(first, second)
    first_embedding = extract_fingerprint_embedding(generate_capture(101, 1, "fingerprint"))
    second_embedding = extract_fingerprint_embedding(generate_capture(101, 1, "fingerprint"))
    assert np.array_equal(first_embedding, second_embedding)


def test_median_filter_removes_isolated_impulses():
    image = np.zeros((16, 16), dtype=np.float32)
    image[8, 8] = 100.0
    assert median_filter(image).max() == 0.0


def test_template_version_is_gabor_and_old_templates_are_invalid():
    assert FINGERPRINT_TEMPLATE_VERSION == "fingerprint-gabor-v1"
    template = json.loads(extract_fingerprint_template(make_fingerprint(3)))
    assert template["model_version"] == "fingerprint-gabor-v1"
    template["model_version"] = "fingerprint-demo-v1"  # enrolled before R-039: re-enrol
    with pytest.raises(InvalidTemplateError):
        deserialize_fingerprint_template(json.dumps(template).encode())


def test_genuine_scores_exceed_impostor_scores_on_synthetic_ridge_patterns():
    """Sanity check on the synthetic ridge generator (not a claim about real fingers)."""
    embeddings = {
        (identity, capture): extract_fingerprint_embedding(
            generate_capture(identity, 1000 + capture, "fingerprint"))
        for identity in range(100, 112) for capture in range(3)
    }
    genuine = [
        match_fingerprints(embeddings[(i, 0)], embeddings[(i, c)])
        for i in range(100, 112) for c in (1, 2)
    ]
    impostor = [
        match_fingerprints(embeddings[(i, 0)], embeddings[(j, 1)])
        for i in range(100, 112) for j in range(100, 112) if i != j
    ]
    assert np.mean(genuine) > np.mean(impostor) + 0.05
    assert np.median(genuine) > np.max(impostor)
