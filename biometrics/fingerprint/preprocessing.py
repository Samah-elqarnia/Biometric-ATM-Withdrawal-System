import numpy as np
from PIL import Image, ImageOps

from biometrics.errors import LowImageQualityError
from biometrics.image_io import decode_image
from .enhancement import median_filter


def preprocess_fingerprint(image_bytes: bytes) -> np.ndarray:
    """Décodage, redimensionnement 128x128, normalisation puis filtre médian 3x3."""
    image = ImageOps.exif_transpose(decode_image(image_bytes)).convert("L")

    if image.width < 32 or image.height < 32:
        raise LowImageQualityError("Fingerprint image is too small")

    image = image.resize((128, 128), Image.Resampling.BILINEAR)
    array = np.asarray(image, dtype=np.float32)
    mean = float(array.mean())
    std = float(array.std())
    if std < 8.0:
        raise LowImageQualityError("Fingerprint contrast is too low")
    return median_filter((array - mean) / (std + 1e-8))
