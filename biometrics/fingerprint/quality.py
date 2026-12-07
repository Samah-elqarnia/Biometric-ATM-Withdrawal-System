import numpy as np

from biometrics.errors import FingerprintUnreadableError


def assess_fingerprint_quality(image: np.ndarray) -> float:
    contrast = float(image.std())
    dx = np.abs(np.diff(image, axis=1)).mean()
    dy = np.abs(np.diff(image, axis=0)).mean()
    quality = (contrast / 5.0 + dx + dy) / 3.0
    quality = max(0.0, min(1.0, quality))
    if quality < 0.08:
        raise FingerprintUnreadableError("Fingerprint quality is too low")
    return quality
