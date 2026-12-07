from io import BytesIO

import numpy as np
from PIL import Image, ImageOps

from biometrics.errors import InvalidImageError, LowImageQualityError


def decode_image(image_bytes: bytes) -> Image.Image:
    if not isinstance(image_bytes, (bytes, bytearray)):
        raise InvalidImageError("Image input must be bytes")
    if len(image_bytes) == 0:
        raise InvalidImageError("Empty image")
    try:
        image = Image.open(BytesIO(bytes(image_bytes)))
        image.load()
    except Exception as exc:
        raise InvalidImageError("Image cannot be decoded") from exc
    return image


def preprocess_face(image_bytes: bytes) -> np.ndarray:
    image = decode_image(image_bytes)
    image = ImageOps.exif_transpose(image).convert("L")
    if image.width < 32 or image.height < 32:
        raise LowImageQualityError("Face image is too small")

    array = np.asarray(image.resize((128, 128), Image.Resampling.BILINEAR), dtype=np.float32)
    mean = float(array.mean())
    std = float(array.std())
    if std < 2.0:
        raise LowImageQualityError("Face image has insufficient contrast")

    array = (array - mean) / (std + 1e-8)
    return array
