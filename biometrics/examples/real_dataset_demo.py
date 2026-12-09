"""Demonstrate enrollment and verification using downloaded public datasets.

WARNING: ARTIFICIAL PAIRING. This script combines an Olivetti face with a SOCOFing
fingerprint, two public datasets of different people. No real person has both
modalities here. It is a technical demonstration of the API only, NOT an
evaluation: never use its output to measure FAR, FRR or EER. The official
evaluation (``scripts/run_experiments.py``, ``biometrics/evaluation/``) pairs
synthetic captures of the same synthetic identity.
"""

import sys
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

PAIRING_WARNING = (
    "WARNING: artificial pairing (Olivetti face + SOCOFing fingerprint, different people). "
    "Technical demonstration only, not an evaluation: do not use for FAR/FRR/EER."
)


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
    print(PAIRING_WARNING, file=sys.stderr)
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
    print(PAIRING_WARNING, file=sys.stderr)


if __name__ == "__main__":
    main()
