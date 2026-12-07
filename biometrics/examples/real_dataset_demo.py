"""Demonstrate enrollment and verification using downloaded public datasets."""

from io import BytesIO
from pathlib import Path

import numpy as np
from PIL import Image
from scipy.io import loadmat

from biometrics.api import (
    extract_face_template,
    extract_fingerprint_template,
    verify_biometrics,
)


ROOT = Path(__file__).resolve().parents[2]


def olivetti_face(index: int) -> bytes:
    mat = loadmat(ROOT / "data" / "raw" / "olivetti.mat")
    pixels = np.asarray(mat["faces"][:, index].reshape(64, 64), dtype=np.uint8)
    output = BytesIO()
    Image.fromarray(pixels, mode="L").save(output, format="PNG")
    return output.getvalue()


def first_socofing_pair() -> tuple[bytes, bytes]:
    root = ROOT / "data" / "extracted" / "socofing"
    real_files = [
        path for path in root.rglob("*.BMP")
        if "/Real/" in path.as_posix()
    ]
    if not real_files:
        raise FileNotFoundError("SOCOFing has not been extracted")

    real = real_files[0]
    altered = next(
        (
            path for path in root.rglob("*.BMP")
            if "/Altered/" in path.as_posix()
            and path.stem.startswith(real.stem + "_")
        ),
        None,
    )
    if altered is None:
        raise FileNotFoundError("No altered matching fingerprint was found")
    return real.read_bytes(), altered.read_bytes()


def main() -> None:
    face_template = extract_face_template(olivetti_face(0))
    fingerprint_template = extract_fingerprint_template(
        first_socofing_pair()[0]
    )
    _, fingerprint_verification = first_socofing_pair()
    result = verify_biometrics(
        olivetti_face(1),
        fingerprint_verification,
        face_template,
        fingerprint_template,
    )
    print(result)


if __name__ == "__main__":
    main()
