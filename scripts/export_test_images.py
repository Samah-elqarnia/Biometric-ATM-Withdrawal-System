"""Export paired test images from the local datasets into ``images/``.

    python scripts/export_test_images.py [--count 100]

Sources (downloaded by ``scripts/download_datasets.py`` into ``data/raw``):

* ``images/faces/face_XX.png``        <- Olivetti Faces (64x64 grayscale)
* ``images/fingerprints/finger_XX.png`` <- SOCOFing "Real" BMPs, one finger
  of one subject per index.

The two datasets describe **different, unrelated people**. ``face_XX`` and
``finger_XX`` are paired only so the API has one client with two modalities;
the pairing is functional, never a claim that both images belong to the same
human. ``images/pairs.csv`` records the real source of every file.

The output is ignored by Git (``*.png``): no biometric image is committed.
"""

from __future__ import annotations

import argparse
import csv
import io
import zipfile
from pathlib import Path

import numpy as np
from PIL import Image
from scipy.io import loadmat

ROOT = Path(__file__).resolve().parents[1]
RAW = ROOT / "data" / "raw"
OUTPUT = ROOT / "images"

# Olivetti: 40 subjects x 10 captures. Spread the 100 exports over every
# subject before reusing a subject, so face_01..face_40 are 40 different people.
OLIVETTI_SUBJECTS = 40
OLIVETTI_CAPTURES = 10


def _require(path: Path) -> Path:
    if not path.exists():
        raise SystemExit(
            f"Missing {path}. Run: python scripts/download_datasets.py"
        )
    return path


def olivetti_faces(count: int):
    """Yield (index, subject, capture, PIL image)."""
    data = loadmat(_require(RAW / "olivetti.mat"))["faces"]
    if data.shape[0] != 4096:
        raise SystemExit(f"Unexpected Olivetti shape: {data.shape}")
    for index in range(count):
        subject = index % OLIVETTI_SUBJECTS
        capture = index // OLIVETTI_SUBJECTS
        if capture >= OLIVETTI_CAPTURES:
            raise SystemExit("Requested more Olivetti captures than available")
        column = subject * OLIVETTI_CAPTURES + capture
        pixels = np.asarray(data[:, column], dtype=np.uint8).reshape(64, 64)
        yield index + 1, subject + 1, capture + 1, Image.fromarray(pixels, mode="L")


def socofing_fingerprints(count: int):
    """Yield (index, subject, finger, PIL image) using one finger per subject."""
    archive_path = _require(RAW / "socofing.zip")
    with zipfile.ZipFile(archive_path) as archive:
        real = sorted(
            name for name in archive.namelist()
            if "/Real/" in name and name.lower().endswith(".bmp")
        )
        if not real:
            raise SystemExit("No SOCOFing Real images found")
        by_subject: dict[int, str] = {}
        for name in real:
            parts = Path(name).stem.split("__", 1)
            if len(parts) != 2 or not parts[0].isdigit():
                continue
            by_subject.setdefault(int(parts[0]), name)
        subjects = sorted(by_subject)[:count]
        if len(subjects) < count:
            raise SystemExit(
                f"Only {len(subjects)} SOCOFing subjects available, {count} requested"
            )
        for index, subject in enumerate(subjects, start=1):
            name = by_subject[subject]
            finger = Path(name).stem.split("__", 1)[1]
            image = Image.open(io.BytesIO(archive.read(name))).convert("L")
            yield index, subject, finger, image


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--count", type=int, default=100)
    args = parser.parse_args()
    count = args.count
    if count < 1:
        parser.error("--count must be positive")

    faces_dir = OUTPUT / "faces"
    fingers_dir = OUTPUT / "fingerprints"
    faces_dir.mkdir(parents=True, exist_ok=True)
    fingers_dir.mkdir(parents=True, exist_ok=True)

    rows = []
    faces = list(olivetti_faces(count))
    fingers = list(socofing_fingerprints(count))
    for (index, subject, capture, face), (_, finger_subject, finger, finger_img) in zip(
        faces, fingers, strict=True
    ):
        face_name = f"face_{index:02d}.png"
        finger_name = f"finger_{index:02d}.png"
        face.save(faces_dir / face_name, format="PNG", optimize=True)
        finger_img.save(fingers_dir / finger_name, format="PNG", optimize=True)
        rows.append({
            "index": index,
            "face_file": f"faces/{face_name}",
            "face_source": "Olivetti Faces",
            "face_subject": subject,
            "face_capture": capture,
            "finger_file": f"fingerprints/{finger_name}",
            "finger_source": "SOCOFing Real",
            "finger_subject": finger_subject,
            "finger_code": finger,
        })

    with (OUTPUT / "pairs.csv").open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=list(rows[0]))
        writer.writeheader()
        writer.writerows(rows)
    print(f"{count} face images -> {faces_dir}")
    print(f"{count} fingerprint images -> {fingers_dir}")
    print(f"Pairing and provenance -> {OUTPUT / 'pairs.csv'}")


if __name__ == "__main__":
    main()
