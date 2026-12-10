from io import BytesIO

import numpy as np
from PIL import Image

from biometrics.api import (
    extract_face_template,
    extract_fingerprint_template,
    verify_biometrics,
)


def synthetic_image(seed: int, size: tuple[int, int] = (128, 128)) -> bytes:
    rng = np.random.default_rng(seed)
    yy, xx = np.mgrid[0:size[0], 0:size[1]]
    pattern = np.sin(xx * 0.18 + yy * 0.09 + seed) * 40
    array = np.clip(128 + pattern + rng.normal(0, 8, size=size), 0, 255).astype(
        np.uint8
    )
    output = BytesIO()
    Image.fromarray(array, mode="L").save(output, format="PNG")
    return output.getvalue()


def main() -> None:
    face = synthetic_image(11)
    fingerprint = synthetic_image(23)
    face_template = extract_face_template(face)
    fingerprint_template = extract_fingerprint_template(fingerprint)

    result = verify_biometrics(
        face,
        fingerprint,
        face_template,
        fingerprint_template,
    )
    print("Authentique (mêmes captures que l'enrôlement) :", result)

    # Imposteur : capture synthétique d'une autre identité, face au gabarit enrôlé.
    impostor = verify_biometrics(
        synthetic_image(97),
        synthetic_image(131),
        face_template,
        fingerprint_template,
    )
    print("Imposteur (autre identité) :", impostor)
    if impostor["decision"] != "rejected":
        raise SystemExit("La démo attend un refus de l'imposteur.")


if __name__ == "__main__":
    main()
