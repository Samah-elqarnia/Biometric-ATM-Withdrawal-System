"""One image-input contract shared by both modalities."""

from io import BytesIO

from PIL import Image

from biometrics.config import MAX_IMAGE_BYTES
from biometrics.errors import InvalidImageError, LowImageQualityError

ALLOWED_FORMATS = {"JPEG", "PNG", "BMP"}
MAX_DIMENSION = 4096


def decode_image(image_bytes: bytes) -> Image.Image:
    if not isinstance(image_bytes, (bytes, bytearray)):
        raise InvalidImageError("Image input must be bytes")
    if not image_bytes or len(image_bytes) > MAX_IMAGE_BYTES:
        raise InvalidImageError("Image must be nonempty and at most 10 MB")
    try:
        image = Image.open(BytesIO(image_bytes))
        if image.format not in ALLOWED_FORMATS:
            raise InvalidImageError("Only JPEG, PNG and BMP are accepted")
        if image.width > MAX_DIMENSION or image.height > MAX_DIMENSION:
            # E1-12: an oversized image is not a usable capture, it is a refused
            # input (INVALID_IMAGE), not a quality verdict on a real capture.
            raise InvalidImageError("Image dimensions exceed 4096 pixels")
        image.load()
    except (InvalidImageError, LowImageQualityError):
        raise
    except Exception as exc:
        raise InvalidImageError("Image cannot be decoded") from exc
    return image
