"""Run real-dataset face and fingerprint experiments and save reproducible results."""

import argparse
from collections import defaultdict
from pathlib import Path
import json
import random
import zipfile
import subprocess
import numpy as np
from scipy.io import loadmat
from PIL import Image

from biometrics.api import extract_face_template, extract_fingerprint_template
from biometrics.face.feature_extraction import deserialize_face_template
from biometrics.face.matching import match_embeddings
from biometrics.fingerprint.feature_extraction import (
    deserialize_fingerprint_template,
)
from biometrics.fingerprint.matching import match_fingerprints
from biometrics.evaluation.metrics import calculate_far_frr_eer, compute_roc
from biometrics.evaluation.roc_curve import write_roc_curve, write_roc_json


ROOT = Path(__file__).resolve().parents[1]
RAW = ROOT / "data" / "raw"
EXTRACTED = ROOT / "data" / "extracted"
# Sortie par défaut distincte du dossier versionné `results/` : ce script produit
# un autre format que results/metrics.json (vérifié par test_evaluation.py) et
# ne doit jamais l'écraser. Dossier régénérable, non versionné.
DEFAULT_OUTPUT_DIR = ROOT / "biometrics" / "evaluation" / "results_experiments"
RANDOM = random.Random(2026)


def extract_zip(name: str) -> Path:
    archive = RAW / f"{name}.zip"
    if not archive.exists():
        raise FileNotFoundError(f"Missing {archive}. Run scripts/download_datasets.py")
    target = EXTRACTED / name
    marker = target / ".extracted"
    if marker.exists():
        return target
    target.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(archive) as zipped:
        zipped.extractall(target)

    if name == "lfw":
        inner_archives = list(target.rglob("LFW-Beautified-dataset.zip"))
        if inner_archives:
            nested_target = target / "dataset"
            nested_target.mkdir(parents=True, exist_ok=True)
            inner = inner_archives[0]
            assembled = inner.with_name("LFW-Beautified-dataset-assembled.zip")
            if not assembled.exists():
                split_parts = sorted(inner.parent.glob("LFW-Beautified-dataset.z[0-9][0-9]"))
                with assembled.open("wb") as destination:
                    with inner.open("rb") as source:
                        destination.write(source.read())
                    for part in split_parts:
                        with part.open("rb") as source:
                            destination.write(source.read())
            with zipfile.ZipFile(assembled) as zipped:
                zipped.extractall(nested_target)
    marker.write_text("extracted", encoding="utf-8")
    return target


def find_files(root: Path, suffixes: tuple[str, ...]) -> list[Path]:
    return sorted(
        path for path in root.rglob("*")
        if path.is_file() and path.suffix.lower() in suffixes
    )


def face_experiment(max_pairs: int = 250) -> dict:
    mat_path = RAW / "olivetti.mat"
    if not mat_path.exists():
        raise FileNotFoundError(
            f"Missing {mat_path}. Run scripts/download_datasets.py"
        )
    mat = loadmat(mat_path)
    data = mat["faces"]
    if data.shape[0] != 4096:
        raise ValueError(f"Unexpected Olivetti data shape: {data.shape}")

    # 40 subjects with 10 images each.
    images = [
        np.asarray(data[:, index].reshape(64, 64), dtype=np.float32)
        for index in range(data.shape[1])
    ]
    identity_files = defaultdict(list)
    for index, image in enumerate(images):
        identity_files[index // 10].append(image)

    positive = []
    for identity, samples in identity_files.items():
        for first_index in range(0, len(samples), 2):
            if first_index + 1 >= len(samples):
                break
            positive.append((samples[first_index], samples[first_index + 1]))
            if len(positive) >= max_pairs:
                break
        if len(positive) >= max_pairs:
            break

    negative = []
    identities = sorted(identity_files)
    while len(negative) < max_pairs:
        first_identity, second_identity = RANDOM.sample(identities, 2)
        negative.append((
            RANDOM.choice(identity_files[first_identity]),
            RANDOM.choice(identity_files[second_identity]),
        ))

    positive_scores = []
    def image_bytes(image: np.ndarray) -> bytes:
        if image.dtype == np.uint8:
            array = image
        else:
            normalized = image if float(image.max()) <= 1.0 else image / 255.0
            array = np.clip(normalized * 255.0, 0, 255).astype(np.uint8)
        from io import BytesIO
        output = BytesIO()
        Image.fromarray(array, mode="L").save(output, format="PNG")
        return output.getvalue()

    for first, second in positive:
        template1 = extract_face_template(image_bytes(first))
        template2 = extract_face_template(image_bytes(second))
        positive_scores.append(match_embeddings(
            deserialize_face_template(template1),
            deserialize_face_template(template2),
        ))

    negative_scores = []
    for first, second in negative:
        template1 = extract_face_template(image_bytes(first))
        template2 = extract_face_template(image_bytes(second))
        negative_scores.append(match_embeddings(
            deserialize_face_template(template1),
            deserialize_face_template(template2),
        ))

    threshold = 0.75
    metrics = calculate_far_frr_eer(positive_scores, negative_scores, threshold)
    metrics["roc"] = compute_roc(positive_scores, negative_scores)
    metrics["positive_pairs"] = len(positive_scores)
    metrics["negative_pairs"] = len(negative_scores)
    metrics["dataset"] = "Olivetti Faces"
    return metrics


def fingerprint_experiment(max_pairs: int = 250) -> dict:
    root = extract_zip("socofing")
    real_files = find_files(root, (".bmp", ".png", ".jpg"))
    real_files = [path for path in real_files if "/Real/" in path.as_posix()]
    altered_files = [path for path in real_files if False]

    all_bmp = find_files(root, (".bmp", ".png", ".jpg"))
    altered_bmp = [
        path for path in all_bmp
        if "/Altered/" in path.as_posix()
    ]

    real_by_key = {}
    for path in real_files:
        key = path.stem
        real_by_key[key] = path

    positive = []
    for altered in altered_bmp:
        stem = altered.stem
        parts = stem.rsplit("_", 1)
        if len(parts) != 2:
            continue
        subject_finger = parts[0]
        real = real_by_key.get(subject_finger)
        if real is not None:
            positive.append((real, altered))
            if len(positive) >= max_pairs:
                break

    by_subject = defaultdict(list)
    for path in real_files:
        subject = path.stem.split("__", 1)[0]
        by_subject[subject].append(path)
    subjects = sorted(by_subject)

    negative = []
    while len(negative) < max_pairs and len(subjects) >= 2:
        first_subject, second_subject = RANDOM.sample(subjects, 2)
        first = RANDOM.choice(by_subject[first_subject])
        second = RANDOM.choice(by_subject[second_subject])
        negative.append((first, second))

    positive_scores = []
    for first, second in positive:
        template1 = extract_fingerprint_template(first.read_bytes())
        template2 = extract_fingerprint_template(second.read_bytes())
        positive_scores.append(match_fingerprints(
            deserialize_fingerprint_template(template1),
            deserialize_fingerprint_template(template2),
        ))

    negative_scores = []
    for first, second in negative:
        template1 = extract_fingerprint_template(first.read_bytes())
        template2 = extract_fingerprint_template(second.read_bytes())
        negative_scores.append(match_fingerprints(
            deserialize_fingerprint_template(template1),
            deserialize_fingerprint_template(template2),
        ))

    threshold = 0.75
    metrics = calculate_far_frr_eer(positive_scores, negative_scores, threshold)
    metrics["roc"] = compute_roc(positive_scores, negative_scores)
    metrics["positive_pairs"] = len(positive_scores)
    metrics["negative_pairs"] = len(negative_scores)
    metrics["dataset"] = "SOCOFing"
    return metrics


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--output-dir",
        default=str(DEFAULT_OUTPUT_DIR),
        help="Dossier de sortie (défaut : %(default)s)",
    )
    return parser


def main(argv: list[str] | None = None) -> None:
    args = build_parser().parse_args(argv)
    output_dir = Path(args.output_dir)
    face = face_experiment()
    fingerprint = fingerprint_experiment()

    results = {
        "status": "executed",
        "thresholds": {
            "face": 0.75,
            "fingerprint": 0.75,
            "fusion": 0.75,
            "weight": 0.5,
        },
        "face": face,
        "fingerprint": fingerprint,
    }
    output_dir.mkdir(parents=True, exist_ok=True)
    (output_dir / "metrics.json").write_text(
        json.dumps(results, indent=2),
        encoding="utf-8",
    )
    write_roc_curve(face["roc"], str(output_dir / "face_roc.png"))
    write_roc_json(face["roc"], str(output_dir / "face_roc.json"))
    write_roc_curve(fingerprint["roc"], str(output_dir / "fingerprint_roc.png"))
    write_roc_json(fingerprint["roc"], str(output_dir / "fingerprint_roc.json"))
    print(json.dumps(results, indent=2))


if __name__ == "__main__":
    main()
