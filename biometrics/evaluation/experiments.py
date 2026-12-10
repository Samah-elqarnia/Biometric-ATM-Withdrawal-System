"""Paired 1:1 evaluation on disjoint identities.

By default, generates *synthetic patterns*, not human biometrics. To evaluate
consented paired captures, supply a private manifest and provenance file;
no source images or subject identifiers are written to the results.

    python -m biometrics.evaluation.experiments
    python -m biometrics.evaluation.experiments --manifest datasets/pairs.csv \
        --provenance datasets/provenance.json --output-dir data/real-evaluation
"""

import argparse
import csv
import json
from dataclasses import dataclass
from datetime import datetime, timezone
from io import BytesIO
from pathlib import Path

import numpy as np
from PIL import Image

from biometrics.config import (
    FACE_THRESHOLD, FINGERPRINT_THRESHOLD, FUSION_THRESHOLD, FUSION_WEIGHT,
    MODEL_VERSION,
)
from biometrics.evaluation.metrics import (
    calculate_far_frr_eer, calculate_gated_metrics, compute_gated_roc, compute_roc,
)
from biometrics.evaluation.roc_curve import write_roc_curve, write_roc_json
from biometrics.face.feature_extraction import extract_face_embedding
from biometrics.face.matching import match_embeddings
from biometrics.fingerprint.feature_extraction import extract_fingerprint_embedding
from biometrics.fingerprint.matching import match_fingerprints
from biometrics.fusion.decision import make_decision
from biometrics.fusion.score_fusion import fuse_scores

N_IDENTITIES = 40
VALIDATION_IDENTITIES = 20
CAPTURES_PER_IDENTITY = 3
NEGATIVE_SAMPLES = 300
NEGATIVE_SEED = 2026
WEIGHTS = [round(i / 10, 1) for i in range(1, 10)]


@dataclass
class PairedIdentity:
    identity_seed: int
    face_captures: list[bytes]
    fingerprint_captures: list[bytes]


@dataclass(frozen=True)
class Trial:
    face: float
    fingerprint: float


def _base_pattern(rng: np.random.Generator, amplitude: float) -> np.ndarray:
    yy, xx = np.mgrid[0:128, 0:128].astype(np.float32)
    base = np.zeros((128, 128), dtype=np.float32)
    for _ in range(4):
        freq_x = rng.uniform(0.03, 0.18)
        freq_y = rng.uniform(0.03, 0.18)
        phase = rng.uniform(0.0, 2.0 * np.pi)
        base += np.sin(2.0 * np.pi * (freq_x * xx + freq_y * yy) + phase) * (
            amplitude / 4.0
        )
    for _ in range(6):
        center_x, center_y = rng.uniform(20.0, 108.0, size=2)
        sigma = rng.uniform(8.0, 22.0)
        amp = rng.uniform(-amplitude, amplitude)
        base += amp * np.exp(
            -((xx - center_x) ** 2 + (yy - center_y) ** 2) / (2.0 * sigma * sigma)
        )
    return base


def _ridge_pattern(
    identity_rng: np.random.Generator, capture_rng: np.random.Generator,
) -> np.ndarray:
    """Synthetic ridge-like field, NOT a real fingerprint (no minutiae, no core/delta).

    Identity-specific: main orientation, ridge frequency (period about 8-12 px) and a
    smooth low-frequency phase warp that bends the ridges locally.
    Per capture: a translation of up to 3 px, a small rotation (+-0.05 rad) and a smooth
    amplitude modulation (uneven pressure). Pixel noise is added by the caller.
    """
    yy, xx = np.mgrid[0:128, 0:128].astype(np.float32)
    theta = identity_rng.uniform(0.0, np.pi)
    frequency = identity_rng.uniform(0.085, 0.125)
    warp = np.zeros((128, 128), dtype=np.float32)
    for _ in range(3):
        wx, wy = identity_rng.uniform(-0.02, 0.02, size=2)
        warp += identity_rng.uniform(1.0, 3.0) * np.sin(
            2.0 * np.pi * (wx * xx + wy * yy) + identity_rng.uniform(0.0, 2.0 * np.pi)
        )
    shift_x, shift_y = capture_rng.uniform(-3.0, 3.0, size=2)
    theta_capture = theta + capture_rng.uniform(-0.05, 0.05)
    x, y = xx + shift_x - 64.0, yy + shift_y - 64.0
    along = x * np.cos(theta_capture) + y * np.sin(theta_capture)
    ridges = np.sin(2.0 * np.pi * frequency * along + warp)
    pressure = 1.0 + 0.2 * np.sin(
        2.0 * np.pi * (capture_rng.uniform(-0.01, 0.01) * xx
                       + capture_rng.uniform(-0.01, 0.01) * yy)
        + capture_rng.uniform(0.0, 2.0 * np.pi)
    )
    return ridges * pressure


def generate_capture(identity_seed: int, capture_seed: int, modality: str) -> bytes:
    """Synthetic *texture* only; it must not be presented as a face/fingerprint.

    The face modality is a sum of smooth sinusoids and Gaussian blobs. The fingerprint
    modality is an oriented sinusoidal ridge field (see `_ridge_pattern`), so that the
    ridge-based quality control applies to it.
    """
    if modality not in ("face", "fingerprint"):
        raise ValueError("Modality must be 'face' or 'fingerprint'")
    offset = 0 if modality == "face" else 1
    base_rng = np.random.default_rng(identity_seed * 2 + offset)
    noise_rng = np.random.default_rng(
        identity_seed * 1000 + capture_seed * 10 + offset
    )
    amplitude = 65.0 if modality == "face" else 75.0
    noise_sigma = 10.0 if modality == "face" else 14.0
    if modality == "face":
        base = _base_pattern(base_rng, amplitude)
    else:
        base = amplitude * _ridge_pattern(base_rng, noise_rng)
    noise = noise_rng.normal(0.0, noise_sigma, size=(128, 128))
    array = np.clip(128.0 + base + noise, 0.0, 255.0).astype(np.uint8)
    output = BytesIO()
    Image.fromarray(array, mode="L").save(output, format="PNG")
    return output.getvalue()


def build_dataset(
    n_identities: int = N_IDENTITIES,
    captures_per_identity: int = CAPTURES_PER_IDENTITY,
) -> list[PairedIdentity]:
    identities = []
    for index in range(n_identities):
        identity_seed = 100 + index
        face, finger = [], []
        for capture in range(captures_per_identity):
            seed = 1000 + index * 10 + capture
            face.append(generate_capture(identity_seed, seed, "face"))
            finger.append(generate_capture(identity_seed, seed, "fingerprint"))
        identities.append(PairedIdentity(identity_seed, face, finger))
    return identities


def load_manifest(manifest: Path, provenance: Path) -> tuple[list[PairedIdentity], int, dict]:
    """Read private paired images; reject cross-split identities and missing provenance.

    One row per probe; enrollment paths must be identical on repeated rows.
    Paths are relative to the manifest's directory and cannot escape it.
    """
    metadata = json.loads(provenance.read_text(encoding="utf-8"))
    if not isinstance(metadata, dict) or not metadata.get("origin") or not metadata.get("license") or (
        metadata.get("consent") is not True
    ):
        raise ValueError("Provenance must document origin/license and attest consent=true")
    columns = (
        "identity_id", "split", "face_enrollment", "fingerprint_enrollment",
        "face_probe", "fingerprint_probe",
    )
    base = manifest.resolve().parent

    def image(path: str) -> bytes:
        resolved = (base / path).resolve()
        if not resolved.is_relative_to(base):
            raise ValueError("Image paths must remain inside the private dataset")
        return resolved.read_bytes()

    groups: dict[str, tuple[str, PairedIdentity, tuple[str, str]]] = {}
    with manifest.open(encoding="utf-8", newline="") as handle:
        reader = csv.DictReader(handle)
        if not reader.fieldnames or not set(columns).issubset(reader.fieldnames):
            raise ValueError(f"Manifest columns required: {', '.join(columns)}")
        for row in reader:
            identity, split = row["identity_id"], row["split"]
            if not identity or split not in ("validation", "test"):
                raise ValueError("Every row needs an identity and validation/test split")
            paths = (row["face_enrollment"], row["fingerprint_enrollment"])
            if identity not in groups:
                groups[identity] = (
                    split, PairedIdentity(
                        len(groups), [image(paths[0])], [image(paths[1])]
                    ), paths,
                )
            prior_split, entry, prior_paths = groups[identity]
            if prior_split != split or prior_paths != paths:
                raise ValueError("Identity may not cross splits or change enrollment")
            entry.face_captures.append(image(row["face_probe"]))
            entry.fingerprint_captures.append(image(row["fingerprint_probe"]))
    ordered = [
        [entry for split, entry, _ in groups.values() if split == target]
        for target in ("validation", "test")
    ]
    if any(len(group) < 2 for group in ordered):
        raise ValueError("Each split needs at least two distinct paired identities")
    return ordered[0] + ordered[1], len(ordered[0]), {
        "type": "private-paired", "provenance": metadata,
    }


def collect_paired_trials(
    identities: list[PairedIdentity],
) -> tuple[list[Trial], list[Trial]]:
    """Same (enrolled identity, probe identity/capture) trial in both modalities."""
    if len(identities) < 2:
        raise ValueError("At least two identities are required")
    face = [
        [extract_face_embedding(capture) for capture in identity.face_captures]
        for identity in identities
    ]
    finger = [
        [extract_fingerprint_embedding(capture) for capture in identity.fingerprint_captures]
        for identity in identities
    ]

    def score(enrolled: int, probe: int, capture: int) -> Trial:
        return Trial(
            match_embeddings(face[enrolled][0], face[probe][capture]),
            match_fingerprints(finger[enrolled][0], finger[probe][capture]),
        )

    genuine = [
        score(index, index, probe)
        for index, identity in enumerate(identities)
        for probe in range(1, len(identity.face_captures))
    ]
    rng = np.random.default_rng(NEGATIVE_SEED)
    impostor = []
    for _ in range(NEGATIVE_SAMPLES):
        claimed, other = rng.choice(len(identities), size=2, replace=False)
        probe = int(rng.integers(1, len(identities[other].face_captures)))
        impostor.append(score(int(claimed), int(other), probe))
    return genuine, impostor


def _modality(trials: list[Trial], field: str) -> list[float]:
    return [getattr(trial, field) for trial in trials]


def _threshold_candidates(positive: list[float], negative: list[float]) -> list[float]:
    values = sorted(set(positive + negative))
    return [0.0, 1.0] + [
        (left + right) / 2 for left, right in zip(values, values[1:])
    ] + values


def select_threshold(
    positive_scores: list[float],
    negative_scores: list[float],
    positive_gate: list[bool] | None = None,
    negative_gate: list[bool] | None = None,
) -> float:
    """Minimize validation FAR + FRR; break ties with balanced rates and margin."""
    if not positive_scores or not negative_scores:
        raise ValueError("Both trial classes are needed")
    positive = np.asarray(positive_scores)
    negative = np.asarray(negative_scores)
    pg = np.asarray(positive_gate if positive_gate is not None else
                    [True] * len(positive), dtype=bool)
    ng = np.asarray(negative_gate if negative_gate is not None else
                    [True] * len(negative), dtype=bool)
    if len(pg) != len(positive) or len(ng) != len(negative):
        raise ValueError("Gates must match trial counts")
    values = np.concatenate((positive, negative))
    # When modality gates already reject every impostor, avoid selecting a
    # meaningless fusion threshold of zero. Prefer a discriminative midpoint.
    target = (float(np.min(positive)) + float(np.max(negative))) / 2
    return min(
        _threshold_candidates(positive_scores, negative_scores),
        key=lambda threshold: (
            np.mean(ng & (negative >= threshold))
            + np.mean(~(pg & (positive >= threshold))),
            abs(np.mean(ng & (negative >= threshold))
                - np.mean(~(pg & (positive >= threshold)))),
            abs(threshold - target),
            -float(np.min(np.abs(values - threshold))),
            abs(threshold - 0.75),
        ),
    )


def _fusion(trials: list[Trial], weight: float) -> list[float]:
    return [fuse_scores(trial.face, trial.fingerprint, weight) for trial in trials]


def choose_parameters(genuine: list[Trial], impostor: list[Trial]) -> dict:
    face = round(select_threshold(
        _modality(genuine, "face"), _modality(impostor, "face")
    ), 4)
    finger = round(select_threshold(
        _modality(genuine, "fingerprint"), _modality(impostor, "fingerprint")
    ), 4)
    pg = [trial.face >= face and trial.fingerprint >= finger for trial in genuine]
    ng = [trial.face >= face and trial.fingerprint >= finger for trial in impostor]
    candidates = []
    for weight in WEIGHTS:
        threshold = round(select_threshold(
            _fusion(genuine, weight), _fusion(impostor, weight), pg, ng
        ), 4)
        decisions_positive = [
            make_decision(t.face, t.fingerprint, fuse_scores(t.face, t.fingerprint, weight),
                          face, finger, threshold) == "accepted"
            for t in genuine
        ]
        decisions_negative = [
            make_decision(t.face, t.fingerprint, fuse_scores(t.face, t.fingerprint, weight),
                          face, finger, threshold) == "accepted"
            for t in impostor
        ]
        far = np.mean(decisions_negative)
        frr = np.mean([not accepted for accepted in decisions_positive])
        candidates.append((far + frr, abs(far - frr), abs(weight - 0.5),
                           weight, threshold))
    _, _, _, weight, fusion = min(candidates)
    return {"weight": weight, "face": face, "fingerprint": finger, "fusion": fusion}


def evaluate_split(
    positive_scores: list[float],
    negative_scores: list[float],
    threshold: float,
) -> dict:
    metrics = calculate_far_frr_eer(positive_scores, negative_scores, threshold)
    metrics["roc"] = compute_roc(positive_scores, negative_scores)
    return metrics


def run_protocol(
    dataset: list[PairedIdentity] | None = None,
    validation_count: int = VALIDATION_IDENTITIES,
) -> dict:
    dataset = build_dataset() if dataset is None else dataset
    if validation_count < 2 or len(dataset) - validation_count < 2:
        raise ValueError("Validation and test each need at least two identities")
    validation = collect_paired_trials(dataset[:validation_count])
    test = collect_paired_trials(dataset[validation_count:])
    thresholds = choose_parameters(*validation)
    genuine, impostor = test

    results, roc = {}, {}
    for modality in ("face", "fingerprint"):
        positive, negative = _modality(genuine, modality), _modality(impostor, modality)
        results[modality] = calculate_far_frr_eer(
            positive, negative, thresholds[modality]
        )
        roc[modality] = compute_roc(positive, negative)
    results["fusion"] = calculate_gated_metrics(
        _modality(genuine, "face"), _modality(genuine, "fingerprint"),
        _modality(impostor, "face"), _modality(impostor, "fingerprint"),
        weight=thresholds["weight"], face_threshold=thresholds["face"],
        fingerprint_threshold=thresholds["fingerprint"],
        fusion_threshold=thresholds["fusion"],
    )
    roc["fusion"] = compute_gated_roc(
        _modality(genuine, "face"), _modality(genuine, "fingerprint"),
        _modality(impostor, "face"), _modality(impostor, "fingerprint"),
        thresholds["weight"], thresholds["face"], thresholds["fingerprint"],
    )
    return {
        "thresholds": thresholds, "test": results, "roc": roc,
        "validation_trials": {"genuine": len(validation[0]), "impostor": len(validation[1])},
        "test_trials": {"genuine": len(genuine), "impostor": len(impostor)},
        "identities": {"validation": validation_count, "test": len(dataset) - validation_count},
    }


def build_results_payload(protocol: dict, dataset_metadata: dict | None = None) -> dict:
    metadata = dataset_metadata or {
        "type": "synthetic-demo",
        "origin": "deterministic generated textures; NOT human faces or fingerprints",
        "license": "original generated data, no external data source",
        "consent": "not applicable (no human subjects)",
    }
    return {
        "status": "synthetic_demonstration" if metadata["type"] == "synthetic-demo"
                  else "paired_evaluation",
        "executed_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "model_version": MODEL_VERSION,
        "dataset": {
            **metadata, "identities": protocol["identities"],
            "validation_trials": protocol["validation_trials"],
            "test_trials": protocol["test_trials"],
            "negative_sampling_seed": NEGATIVE_SEED,
            "split": "disjoint identities, paired face/fingerprint on each trial",
        },
        "threshold_selection": {
            "split": "validation", "objective": "minimize FAR + FRR of the AND decision",
            "weights_evaluated": WEIGHTS, **protocol["thresholds"],
        },
        "test_results": protocol["test"],
        "eer_definition": (
            "FAR == FRR crossing of the full test ROC, linearly interpolated; "
            "null if the gated ROC never crosses. Independent of operating threshold."
        ),
        "fusion_roc_definition": (
            "Sweep final threshold with validation-selected face/fingerprint gates fixed."
        ),
        "roc_files": [
            f"roc_{name}.{extension}"
            for name in ("face", "fingerprint", "fusion")
            for extension in ("json", "svg")
        ],
        "limitations": [
            "Synthetic textures cannot establish accuracy on real people.",
            "Face uses a uniform-LBP + HOG histogram descriptor (no ArcFace; detection is opt-in and not exercised by the synthetic textures). Fingerprint uses a "
            "median filter, Gabor ridge enhancement and orientation-field descriptors, "
            "not minutiae; its synthetic captures are oriented sinusoidal ridge fields.",
            "No liveness protection (photo/video/fake finger) or population bias study.",
        ],
        "configured_demo_thresholds_at_run": {
            "face": FACE_THRESHOLD, "fingerprint": FINGERPRINT_THRESHOLD,
            "fusion": FUSION_THRESHOLD, "weight": FUSION_WEIGHT,
        },
    }


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--manifest", type=Path)
    parser.add_argument("--provenance", type=Path)
    parser.add_argument("--output-dir", type=Path)
    args = parser.parse_args()
    if args.manifest:
        if not args.provenance or not args.output_dir:
            parser.error("Private data require --provenance and --output-dir")
        dataset, validation_count, metadata = load_manifest(args.manifest, args.provenance)
        output_dir = args.output_dir
    else:
        if args.provenance:
            parser.error("--provenance requires --manifest")
        dataset, validation_count, metadata = build_dataset(), VALIDATION_IDENTITIES, None
        output_dir = args.output_dir or Path(__file__).resolve().parent / "results"
    protocol = run_protocol(dataset, validation_count)
    payload = build_results_payload(protocol, metadata)
    output_dir.mkdir(parents=True, exist_ok=True)
    (output_dir / "metrics.json").write_text(
        json.dumps(payload, indent=2, ensure_ascii=False) + "\n", encoding="utf-8"
    )
    for name, rows in protocol["roc"].items():
        write_roc_json(rows, str(output_dir / f"roc_{name}.json"))
        write_roc_curve(rows, str(output_dir / f"roc_{name}.svg"), title=name)
    print(f"{payload['status']} -> {output_dir}")
    print(f"Validation thresholds: {protocol['thresholds']}")
    for name, result in protocol["test"].items():
        print(f"{name}: FAR={result['far']:.4f}, FRR={result['frr']:.4f}, "
              f"EER={result['eer']}")


if __name__ == "__main__":
    main()
