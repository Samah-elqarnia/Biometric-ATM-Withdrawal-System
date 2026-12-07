import json

import numpy as np

from biometrics.config import FACE_TEMPLATE_VERSION
from biometrics.errors import InvalidTemplateError
from .detection import validate_face_region
from .preprocessing import preprocess_face


def extract_face_embedding(face_image: bytes) -> np.ndarray:
    image = preprocess_face(face_image)
    image = validate_face_region(image)
    return image.reshape(128, 128)[::4, ::4].reshape(-1).astype(np.float32)


def serialize_face_template(face_image: bytes) -> bytes:
    embedding = extract_face_embedding(face_image)
    payload = {
        "type": "face",
        "model_version": FACE_TEMPLATE_VERSION,
        "embedding": embedding.tolist(),
    }
    return json.dumps(payload, separators=(",", ":")).encode("utf-8")


def deserialize_face_template(template: bytes) -> np.ndarray:
    try:
        payload = json.loads(bytes(template).decode("utf-8"))
    except Exception as exc:
        raise InvalidTemplateError("Invalid face template") from exc
    if not isinstance(payload, dict) or payload.get("type") != "face" or (
        payload.get("model_version") != FACE_TEMPLATE_VERSION
    ) or "embedding" not in payload:
        raise InvalidTemplateError("Invalid face template structure")
    try:
        embedding = np.asarray(payload["embedding"], dtype=np.float32)
    except (TypeError, ValueError, OverflowError) as exc:
        raise InvalidTemplateError("Invalid face embedding") from exc
    if embedding.ndim != 1 or embedding.size != 1024 or not np.isfinite(embedding).all():
        raise InvalidTemplateError("Invalid face embedding")
    return embedding
