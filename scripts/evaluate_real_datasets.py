"""Evaluate the face and fingerprint modalities on REAL public datasets.

Two separate single-modality protocols (no cross-dataset identity pairing):

* Face: Olivetti Faces, 40 subjects x 10 images. Captures 0-2 are used, 20 subjects
  for threshold selection (validation) and 20 for measurement (test).
* Fingerprint: SOCOFing, left index finger. A real image and its Altered-Easy variant
  of the SAME subject and finger make a genuine trial; different subjects make
  impostor trials. 100 validation subjects, 100 test subjects.

Fusion is NOT measured: no public dataset pairs a face and a fingerprint of the same
person, so a fused score would be invented. The JSON only reports mathematical
bounds that follow from the AND decision.

    python scripts/evaluate_real_datasets.py
    python scripts/evaluate_real_datasets.py --output-dir data/real-evaluation

Requires data/raw/olivetti.mat and data/raw/socofing.zip
(scripts/download_datasets.py). Results are written outside results/ and never
overwrite biometrics/evaluation/results/metrics.json.
"""

import argparse
import json
import zipfile
from collections import defaultdict
from datetime import datetime, timezone
from io import BytesIO
from pathlib import Path

import numpy as np
from scipy.io import loadmat
from PIL import Image

from biometrics.api import extract_face_template, extract_fingerprint_template
from biometrics.config import MODEL_VERSION
from biometrics.evaluation.experiments import select_threshold
from biometrics.evaluation.metrics import calculate_far_frr_eer, compute_roc
from biometrics.evaluation.roc_curve import write_roc_curve, write_roc_json
from biometrics.face.feature_extraction import deserialize_face_template
from biometrics.face.matching import match_embeddings
from biometrics.errors import BiometricError
from biometrics.fingerprint.feature_extraction import (
    deserialize_fingerprint_template,
)
from biometrics.fingerprint.matching import match_fingerprints

ROOT = Path(__file__).resolve().parents[1]
RAW = ROOT / "data" / "raw"
DEFAULT_OUTPUT_DIR = ROOT / "data" / "real-evaluation"

FACE_CAPTURES = 3           # captures 0..2 of each Olivetti subject
FACE_VALIDATION_SUBJECTS = 20
FINGERPRINT_SUBJECTS = 200
FINGERPRINT_VALIDATION_SUBJECTS = 100
IMPOSTOR_TRIALS = 300
VALIDATION_SEED = 2026
TEST_SEED = 2027
PREFERRED_ALTERATIONS = ("CR", "Zcut", "Obl")


def _face_image_bytes(column: np.ndarray) -> bytes:
    image = np.asarray(column, dtype=np.float32).reshape(64, 64)
    if float(image.max()) <= 1.0:
        image = image * 255.0
    array = np.clip(image, 0.0, 255.0).astype(np.uint8)
    output = BytesIO()
    Image.fromarray(array, mode="L").save(output, format="PNG")
    return output.getvalue()


def _face_embeddings() -> dict[tuple[int, int], np.ndarray]:
    path = RAW / "olivetti.mat"
    if not path.exists():
        raise FileNotFoundError(f"Missing {path}. Run scripts/download_datasets.py")
    data = loadmat(path)["faces"]
    if data.shape[0] != 4096 or data.shape[1] % 10:
        raise ValueError(f"Unexpected Olivetti data shape: {data.shape}")
    embeddings = {}
    for index in range(data.shape[1]):
        subject, capture = index // 10, index % 10
        if capture < FACE_CAPTURES:
            embeddings[(subject, capture)] = deserialize_face_template(
                extract_face_template(_face_image_bytes(data[:, index]))
            )
    return embeddings


def _impostor_draws(subjects: list[int], seed: int) -> list[tuple[int, int]]:
    """(claimed subject, probe subject) pairs of distinct identities."""
    rng = np.random.default_rng(seed)
    return [
        tuple(int(value) for value in rng.choice(subjects, size=2, replace=False))
        for _ in range(IMPOSTOR_TRIALS)
    ]


def face_protocol() -> dict:
    embeddings = _face_embeddings()
    subjects = sorted({subject for subject, _ in embeddings})
    validation = subjects[:FACE_VALIDATION_SUBJECTS]
    test = subjects[FACE_VALIDATION_SUBJECTS:]
    if len(validation) < 2 or len(test) < 2:
        raise ValueError("Validation and test each need at least two subjects")

    def trials(split: list[int], seed: int) -> tuple[list[float], list[float]]:
        genuine = [
            match_embeddings(embeddings[(subject, 0)], embeddings[(subject, capture)])
            for subject in split
            for capture in range(1, FACE_CAPTURES)
        ]
        rng = np.random.default_rng([seed, 1])
        impostor = [
            match_embeddings(
                embeddings[(claimed, 0)],
                embeddings[(probe, int(rng.integers(1, FACE_CAPTURES)))],
            )
            for claimed, probe in _impostor_draws(split, seed)
        ]
        return genuine, impostor

    genuine_val, impostor_val = trials(validation, VALIDATION_SEED)
    threshold = round(select_threshold(genuine_val, impostor_val), 4)
    genuine_test, impostor_test = trials(test, TEST_SEED)
    return {
        "dataset": {
            "name": "Olivetti Faces (AT&T)",
            "source": "data/raw/olivetti.mat",
            "license": "historical academic face set; publication rights unchecked",
            "image_size": "64x64 grey",
        },
        "protocol": {
            "identities": {"validation": len(validation), "test": len(test)},
            "captures_per_identity": FACE_CAPTURES,
            "genuine_trials": "capture 0 (enrolment) vs captures 1..2, same subject",
            "impostor_trials": f"{IMPOSTOR_TRIALS} draws, distinct subjects, seeds "
                               f"{VALIDATION_SEED}/{TEST_SEED}",
            "split": "subject-level, disjoint",
        },
        "validation": _summarise(genuine_val, impostor_val, threshold),
        "test": _summarise(genuine_test, impostor_test, threshold),
        "roc": compute_roc(genuine_test, impostor_test),
    }


def _zip_fingerprint_index(archive: zipfile.ZipFile) -> tuple[dict, dict]:
    """Name maps of the Real left-index images and their Altered-Easy variants."""
    real, altered = {}, defaultdict(dict)
    for name in archive.namelist():
        if not name.lower().endswith(".bmp") or "Left_index_finger" not in name:
            continue
        stem = name.rsplit("/", 1)[-1][:-4]
        if "/Real/" in name:
            real[stem] = name
        elif "/Altered/Altered-Easy/" in name:
            for suffix in PREFERRED_ALTERATIONS:
                if stem.endswith("_" + suffix):
                    altered[stem[: -(len(suffix) + 1)]][suffix] = name
                    break
    return real, altered


def fingerprint_protocol(subject_count: int) -> dict:
    path = RAW / "socofing.zip"
    if not path.exists():
        raise FileNotFoundError(f"Missing {path}. Run scripts/download_datasets.py")
    archive = zipfile.ZipFile(path)
    real, altered = _zip_fingerprint_index(archive)
    paired = sorted(
        (int(stem.split("__", 1)[0]), stem)
        for stem in real if stem in altered
    )
    paired = paired[:subject_count]
    if len(paired) < 4:
        raise ValueError("Not enough paired SOCOFing subjects")
    validation = paired[:FINGERPRINT_VALIDATION_SUBJECTS]
    test = paired[FINGERPRINT_VALIDATION_SUBJECTS:]
    if len(validation) < 2 or len(test) < 2:
        raise ValueError("Validation and test each need at least two subjects")

    cache: dict[str, np.ndarray | None] = {}

    def embedding(name: str) -> np.ndarray | None:
        if name not in cache:
            try:
                cache[name] = deserialize_fingerprint_template(
                    extract_fingerprint_template(archive.read(name))
                )
            except BiometricError:
                cache[name] = None
        return cache[name]

    def probe_name(stem: str) -> str:
        variants = altered[stem]
        for suffix in PREFERRED_ALTERATIONS:
            if suffix in variants:
                return variants[suffix]
        raise KeyError(stem)

    def genuine_score(stem: str) -> float | None:
        enrolled, probe = embedding(real[stem]), embedding(probe_name(stem))
        if enrolled is None or probe is None:
            return None
        return match_fingerprints(enrolled, probe)

    def impostor_score(claimed_stem: str, probe_stem: str) -> float | None:
        enrolled, probe = embedding(real[claimed_stem]), embedding(probe_name(probe_stem))
        if enrolled is None or probe is None:
            return None
        return match_fingerprints(enrolled, probe)

    def trials(split: list[tuple[int, str]], seed: int) -> tuple[list, list]:
        genuine = [genuine_score(stem) for _, stem in split]
        rng = np.random.default_rng(seed)
        impostor = [
            impostor_score(
                split[int(first)][1], split[int(second)][1]
            )
            for first, second in (
                rng.choice(len(split), size=2, replace=False)
                for _ in range(IMPOSTOR_TRIALS)
            )
        ]
        return genuine, impostor

    genuine_val, impostor_val = trials(validation, VALIDATION_SEED)
    acquired_val = [s for s in genuine_val + impostor_val if s is not None]
    if len(acquired_val) < 2:
        raise ValueError("No usable validation scores (quality control rejects all)")
    threshold = round(
        select_threshold(
            [s for s in genuine_val if s is not None],
            [s for s in impostor_val if s is not None],
        ),
        4,
    )
    genuine_test, impostor_test = trials(test, TEST_SEED)
    return {
        "dataset": {
            "name": "SOCOFing (left index finger, Real + Altered-Easy)",
            "source": "data/raw/socofing.zip",
            "license": "unchecked: the cited repository ships no license file",
            "alteration_preference": list(PREFERRED_ALTERATIONS),
        },
        "protocol": {
            "identities": {"validation": len(validation), "test": len(test)},
            "genuine_trials": "real capture vs Altered-Easy capture of the same subject "
                              "and finger",
            "impostor_trials": f"{IMPOSTOR_TRIALS} draws, distinct subjects, seeds "
                               f"{VALIDATION_SEED}/{TEST_SEED}",
            "split": "subject-level, disjoint",
            "quality_control": "a probe refused by the ridge quality check counts as "
                               "not acquired and as a rejection (never dropped)",
        },
        "validation": _summarise(genuine_val, impostor_val, threshold),
        "test": _summarise(genuine_test, impostor_test, threshold),
        "roc": _roc(genuine_test, impostor_test),
    }


def _roc(genuine: list, impostor: list) -> list[dict]:
    positive = [s for s in genuine if s is not None]
    negative = [s for s in impostor if s is not None]
    if not positive or not negative:
        return []
    return compute_roc(positive, negative)


def _summarise(genuine: list, impostor: list, threshold: float) -> dict:
    """Operating point; a probe refused by quality control counts as a rejection."""
    positive = [s for s in genuine if s is not None]
    negative = [s for s in impostor if s is not None]
    accepted_genuine = sum(score >= threshold for score in positive)
    accepted_impostor = sum(score >= threshold for score in negative)
    metrics = {
        "genuine_trials": len(genuine),
        "genuine_acquired": len(positive),
        "impostor_trials": len(impostor),
        "impostor_acquired": len(negative),
        "quality_rejected_genuine": len(genuine) - len(positive),
        "quality_rejected_impostor": len(impostor) - len(negative),
        "far": accepted_impostor / len(negative) if negative else None,
        "frr": 1 - accepted_genuine / len(positive) if positive else None,
        "frr_including_fta": (
            1 - accepted_genuine / len(genuine) if genuine else None
        ),
        "far_over_all_probes": (
            accepted_impostor / len(impostor) if impostor else None
        ),
        "threshold": threshold,
    }
    if positive and negative:
        metrics["eer"] = calculate_far_frr_eer(positive, negative, threshold)["eer"]
    else:
        metrics["eer"] = None
    return metrics


def fusion_bounds(face: dict, fingerprint: dict) -> dict:
    """And-decision bounds that need no paired data: no measurement, only limits."""
    face_far, finger_far = face["test"]["far"], fingerprint["test"]["far"]
    face_frr, finger_frr = face["test"]["frr"], fingerprint["test"]["frr"]
    bounds = {}
    if face_far is not None and finger_far is not None:
        bounds["far_upper_bound"] = min(face_far, finger_far)
    if face_frr is not None and finger_frr is not None:
        bounds["frr_lower_bound"] = max(face_frr, finger_frr)
    return {
        "measured": False,
        "reason": (
            "No public dataset gives a face and a fingerprint of the same person. "
            "Pairing Olivetti with SOCOFing would compare different people and "
            "produce a meaningless fused score."
        ),
        "statement": (
            "The decision is face AND fingerprint AND fused score, so "
            "FAR_fusion <= min(FAR_face, FAR_fingerprint) and "
            "FRR_fusion >= max(FRR_face, FRR_fingerprint)."
        ),
        **bounds,
    }


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--output-dir", default=str(DEFAULT_OUTPUT_DIR),
        help="dossier de sortie (défaut : %(default)s)",
    )
    parser.add_argument(
        "--fingerprint-subjects", type=int, default=FINGERPRINT_SUBJECTS,
        help="nombre de sujets SOCOFing appariés (défaut : %(default)s)",
    )
    parser.add_argument(
        "--publish", action="store_true",
        help="copie aussi le JSON dans biometrics/evaluation/results/ pour GET /metrics/real",
    )
    return parser


def main(argv: list[str] | None = None) -> None:
    args = build_parser().parse_args(argv)
    output_dir = Path(args.output_dir)

    face = face_protocol()
    fingerprint = fingerprint_protocol(args.fingerprint_subjects)
    payload = {
        "status": "real_datasets_single_modality",
        "executed_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "model_version": MODEL_VERSION,
        "method": (
            "Threshold chosen on the validation identities (minimise FAR+FRR), then "
            "frozen and applied to disjoint test identities. Real images only, one "
            "modality per protocol."
        ),
        "face": {key: value for key, value in face.items() if key != "roc"},
        "fingerprint": {key: value for key, value in fingerprint.items() if key != "roc"},
        "fusion": fusion_bounds(face, fingerprint),
        "limitations": [
            "Small academic sets: 40 Olivetti subjects, 200 SOCOFing subjects; "
            "confidence intervals are wide and not reported.",
            "SOCOFing genuine trials use an Altered-Easy capture, not a second live "
            "acquisition: this is harder than a real re-touch but not identical.",
            "Olivetti images are 64x64 grey: low resolution depresses every face metric.",
            "No liveness detection: photo, screen replay and fake finger are not tested.",
            "Licences unchecked for publication; never commit the images.",
        ],
    }
    body = json.dumps(payload, indent=2, ensure_ascii=False) + "\n"
    output_dir.mkdir(parents=True, exist_ok=True)
    (output_dir / "metrics_real.json").write_text(body, encoding="utf-8")
    if args.publish:
        published = ROOT / "biometrics/evaluation/results/metrics_real.json"
        published.write_text(body, encoding="utf-8")
        print(f"[publish] {published}")
    for name, rows in (("face", face["roc"]), ("fingerprint", fingerprint["roc"])):
        if rows:
            write_roc_json(rows, str(output_dir / f"roc_{name}_real.json"))
            write_roc_curve(rows, str(output_dir / f"roc_{name}_real.svg"), title=name)
    print(json.dumps({
        "face": {k: payload["face"]["test"].get(k) for k in ("far", "frr", "eer", "threshold")},
        "fingerprint": {
            k: payload["fingerprint"]["test"].get(k)
            for k in ("far", "frr", "eer", "threshold")
        },
        "fusion": payload["fusion"],
        "output": str(output_dir / "metrics_real.json"),
    }, indent=2))


if __name__ == "__main__":
    main()
