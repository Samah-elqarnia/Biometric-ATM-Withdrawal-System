import numpy as np
from PIL import Image, ImageOps

from biometrics.errors import LowImageQualityError
from biometrics.image_io import decode_image


def preprocess_fingerprint(image_bytes: bytes) -> np.ndarray:
    image = ImageOps.exif_transpose(decode_image(image_bytes)).convert("L")

    if image.width < 32 or image.height < 32:
        raise LowImageQualityError("Fingerprint image is too small")

    image = image.resize((128, 128), Image.Resampling.BILINEAR)
    array = np.asarray(image, dtype=np.float32)
    mean = float(array.mean())
    std = float(array.std())
    if std < 8.0:
        raise LowImageQualityError("Fingerprint contrast is too low")
    return (array - mean) / (std + 1e-8)
