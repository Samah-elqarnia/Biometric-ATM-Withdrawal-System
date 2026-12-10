import json

import numpy as np

from biometrics.config import FINGERPRINT_TEMPLATE_VERSION
from biometrics.errors import InvalidTemplateError
from .enhancement import enhance_ridges, orientation_field
from .preprocessing import preprocess_fingerprint
from .quality import assess_fingerprint_quality


def extract_fingerprint_embedding(fingerprint_image: bytes) -> np.ndarray:
    """1024 valeurs : 256 blocs 8x8 x 4 descripteurs sur l'image à crêtes améliorées.

    Descripteurs d'un bloc : cos(2θ) et sin(2θ) pondérés par la cohérence (champ
    d'orientation, peu sensible à un décalage), moyenne et écart-type de l'image
    améliorée par banc de Gabor (écart-type centré sur 1).

    Limite déclarée (E1-3) : le gabarit est un **vecteur de caractéristiques de
    blocs**, sans détection de minuties, sans appariement de minuties et sans
    débruitage dédié. La répartition du travail accepte « minuties ou vecteur de
    caractéristiques » ; ce choix doit être dit, il ne prétend pas à un système
    AFIS. La version du gabarit est ``FINGERPRINT_TEMPLATE_VERSION``.
    """
    image = preprocess_fingerprint(fingerprint_image)
    assess_fingerprint_quality(image)
    enhanced = enhance_ridges(image)
    angle, coherence = orientation_field(image)
    cos2 = coherence * np.cos(2.0 * angle)
    sin2 = coherence * np.sin(2.0 * angle)
    features = []
    for row in range(0, 128, 8):
        for column in range(0, 128, 8):
            window = (slice(row, row + 8), slice(column, column + 8))
            block = enhanced[window]
            features.extend([
                float(cos2[window].mean()),
                float(sin2[window].mean()),
                float(block.mean()),
                float(block.std()) - 1.0,
            ])
    return np.asarray(features, dtype=np.float32)


def serialize_fingerprint_template(fingerprint_image: bytes) -> bytes:
    embedding = extract_fingerprint_embedding(fingerprint_image)
    payload = {
        "type": "fingerprint",
        "model_version": FINGERPRINT_TEMPLATE_VERSION,
        "embedding": embedding.tolist(),
    }
    return json.dumps(payload, separators=(",", ":")).encode("utf-8")


def deserialize_fingerprint_template(template: bytes) -> np.ndarray:
    try:
        payload = json.loads(bytes(template).decode("utf-8"))
    except Exception as exc:
        raise InvalidTemplateError("Invalid fingerprint template") from exc
    if not isinstance(payload, dict) or payload.get("type") != "fingerprint" or (
        payload.get("model_version") != FINGERPRINT_TEMPLATE_VERSION
    ) or "embedding" not in payload:
        raise InvalidTemplateError("Invalid fingerprint template structure")
    try:
        embedding = np.asarray(payload["embedding"], dtype=np.float32)
    except (TypeError, ValueError, OverflowError) as exc:
        raise InvalidTemplateError("Invalid fingerprint embedding") from exc
    if embedding.ndim != 1 or embedding.size != 1024 or not np.isfinite(embedding).all():
        raise InvalidTemplateError("Invalid fingerprint embedding")
    return embedding
