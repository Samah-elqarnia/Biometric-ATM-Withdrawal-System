import numpy as np
from PIL import Image, ImageOps

from biometrics.errors import LowImageQualityError
from biometrics.image_io import decode_image


def preprocess_face(image_bytes: bytes) -> np.ndarray:
    image = decode_image(image_bytes)
    image = ImageOps.exif_transpose(image).convert("L")
    if image.width < 32 or image.height < 32:
        raise LowImageQualityError("Face image is too small")

    array = np.asarray(image.resize((128, 128), Image.Resampling.BILINEAR), dtype=np.float32)
    mean = float(array.mean())
    std = float(array.std())
    if mean < 25.0 or mean > 230.0:
        raise LowImageQualityError("Face image is poorly exposed")
    if std < 2.0:
        raise LowImageQualityError("Face image has insufficient contrast")

    array = (array - mean) / (std + 1e-8)
    if float(np.abs(np.diff(array, axis=1)).mean()) < 0.04:
        raise LowImageQualityError("Face image is too blurred")
    return array
