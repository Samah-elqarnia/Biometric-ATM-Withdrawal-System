"""S-050 / R-037: the face descriptor is a uniform-LBP histogram, not a pixel thumbnail.

The images are synthetic textures (and two public-domain scikit-image photos when that
package is installed): this checks that the descriptor does not contain the image, not
that it recognises people.
"""

from io import BytesIO

import numpy as np
import pytest
from PIL import Image

from biometrics.evaluation.experiments import generate_capture
from biometrics.face.feature_extraction import (
    EMBEDDING_SIZE, extract_face_embedding, hog_descriptor, lbp_descriptor,
)
from biometrics.face.preprocessing import preprocess_face

IDENTITIES = range(100, 130)


def _images() -> list[bytes]:
    return [generate_capture(seed, 1000 + seed, "face") for seed in IDENTITIES]


def _correlation(first: np.ndarray, second: np.ndarray) -> float:
    return abs(float(np.corrcoef(first.ravel(), second.ravel())[0, 1]))


def _upsample(values: np.ndarray, shape: tuple[int, int]) -> np.ndarray:
    small = Image.fromarray(np.asarray(values, dtype=np.float32).reshape(shape), mode="F")
    return np.asarray(small.resize((128, 128), Image.Resampling.BILINEAR))


def _attacks(descriptor: np.ndarray) -> dict[str, np.ndarray]:
    """Naive reconstructions: reshape or upsample the stored vector into a 128x128 image."""
    return {
        "reshape 20x277 + resize": _upsample(descriptor, (20, 277)),
        "reshape 277x20 + resize": _upsample(descriptor, (277, 20)),
        "LBP part 64x59 + resize": _upsample(descriptor[:3776], (64, 59)),
        "HOG part 49x36 + resize": _upsample(descriptor[3776:], (49, 36)),
        "first 1024 as 32x32 + resize": _upsample(descriptor[:1024], (32, 32)),
        "tiled to 128x128": np.resize(descriptor, (128, 128)),
    }


def _leak_statistic(sources: list[np.ndarray], descriptors: list[np.ndarray], attack):
    """Mean |corr| between a reconstruction and its own source, and the same against
    the other images (what chance gives): returns (matched mean, null mean, null std)."""
    recon = [_attacks(d)[attack] if isinstance(attack, str) else attack(d) for d in descriptors]
    matched, null = [], []
    for i, rebuilt in enumerate(recon):
        for j, source in enumerate(sources):
            (matched if i == j else null).append(_correlation(rebuilt, source))
    return float(np.mean(matched)), float(np.mean(null)), float(np.std(null))


def test_descriptor_size_is_not_the_pixel_grid():
    descriptor = extract_face_embedding(_images()[0])
    assert descriptor.shape == (EMBEDDING_SIZE,) == (5540,)
    assert EMBEDDING_SIZE not in (128 * 128, 32 * 32, 64 * 64)
    assert 128 * 128 % EMBEDDING_SIZE != 0 and EMBEDDING_SIZE % 128 != 0
    assert np.isclose(np.linalg.norm(descriptor), 1.0, atol=1e-4)
    assert (descriptor >= 0).all()


def test_descriptor_cannot_be_reshaped_or_upsampled_into_the_image():
    """Bound fixed before measuring: for each naive reconstruction, the mean correlation with
    the true source must not exceed what unrelated images give by more than 3 standard
    errors (N = 30 matched pairs). If the descriptor carried the pixels, the matched
    correlation would stand far above the null."""
    images = _images()
    sources = [preprocess_face(image) for image in images]
    descriptors = [extract_face_embedding(image) for image in images]
    n = len(images)
    for attack in _attacks(descriptors[0]):
        matched, null, spread = _leak_statistic(sources, descriptors, attack)
        assert matched <= null + 3.0 * spread / np.sqrt(n), (attack, matched, null, spread)


def test_the_leak_check_detects_the_old_thumbnail_embedding():
    """Positive control: the former 32x32 sub-sampled thumbnail IS reconstructible, and the
    same check flags it. Without this, the test above could pass for any descriptor."""
    images = _images()
    sources = [preprocess_face(image) for image in images]
    thumbnails = [source[::4, ::4].reshape(-1).astype(np.float32) for source in sources]
    matched, null, spread = _leak_statistic(
        sources, thumbnails, lambda d: _upsample(d, (32, 32))
    )
    assert matched > null + 3.0 * spread / np.sqrt(len(images))


def test_many_different_images_give_different_descriptors():
    descriptors = np.stack([extract_face_embedding(image) for image in _images()])
    n = len(descriptors)
    cosine = descriptors @ descriptors.T
    off_diagonal = cosine[~np.eye(n, dtype=bool)]
    assert off_diagonal.max() < 0.999
    distances = np.linalg.norm(descriptors[:, None] - descriptors[None], axis=2)
    assert (distances[~np.eye(n, dtype=bool)] > 1e-2).all()


def test_same_image_gives_the_same_descriptor_and_noise_keeps_it_close():
    image = _images()[0]
    first = extract_face_embedding(image)
    assert np.array_equal(first, extract_face_embedding(image))
    other_capture = generate_capture(100, 7777, "face")
    same = float(first @ extract_face_embedding(other_capture))
    different = float(first @ extract_face_embedding(_images()[1]))
    assert same > different


def test_hog_descriptor_ignores_a_global_brightness_and_contrast_change():
    rng = np.random.default_rng(4)
    image = rng.normal(size=(128, 128)).astype(np.float32)
    assert np.allclose(hog_descriptor(image), hog_descriptor(3.0 * image + 5.0), atol=1e-4)
    assert hog_descriptor(image).shape == (1764,)


def test_lbp_descriptor_ignores_a_global_brightness_and_contrast_change():
    rng = np.random.default_rng(3)
    image = rng.normal(size=(128, 128)).astype(np.float32)
    assert np.array_equal(lbp_descriptor(image), lbp_descriptor(3.0 * image + 5.0))


@pytest.mark.parametrize("size", [(64, 64), (128, 127)])
def test_png_round_trip_of_other_sizes_still_gives_the_fixed_size(size):
    rng = np.random.default_rng(1)
    pixels = rng.integers(20, 200, size=size, dtype=np.uint8)
    buffer = BytesIO()
    Image.fromarray(pixels, mode="L").save(buffer, format="PNG")
    assert extract_face_embedding(buffer.getvalue()).shape == (5540,)
