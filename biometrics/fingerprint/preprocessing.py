from io import BytesIO

import numpy as np
from PIL import Image, ImageOps

from biometrics.errors import InvalidImageError, LowImageQualityError


def preprocess_fingerprint(image_bytes: bytes) -> np.ndarray:
    if not isinstance(image_bytes, (bytes, bytearray)):
        raise InvalidImageError("Fingerprint input must be bytes")
    if len(image_bytes) == 0:
        raise InvalidImageError("Empty fingerprint image")
    try:
        image = Image.open(BytesIO(bytes(image_bytes))).convert("L")
        image = ImageOps.exif_transpose(image)
    except Exception as exc:
        raise InvalidImageError("Fingerprint image cannot be decoded") from exc

    if image.width < 32 or image.height < 32:
        raise LowImageQualityError("Fingerprint image is too small")

    image = image.resize((128, 128), Image.Resampling.BILINEAR)
    array = np.asarray(image, dtype=np.float32)
    mean = float(array.mean())
    std = float(array.std())
    if std < 8.0:
        raise LowImageQualityError("Fingerprint contrast is too low")
    return (array - mean) / (std + 1e-8)
