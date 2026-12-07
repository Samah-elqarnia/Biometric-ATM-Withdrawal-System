"""Operating-point error rates and equal-error rates on the full ROC."""

from collections.abc import Sequence

import numpy as np


def _scores(positive: Sequence[float], negative: Sequence[float]) -> tuple[np.ndarray, np.ndarray]:
    genuine = np.asarray(positive, dtype=np.float64)
    impostor = np.asarray(negative, dtype=np.float64)
    if not genuine.size or not impostor.size:
        raise ValueError("Positive and negative scores are required")
    if not np.isfinite(genuine).all() or not np.isfinite(impostor).all():
        raise ValueError("Scores must be finite")
    return genuine, impostor

    far = float(np.mean(negative >= threshold))
    frr = float(np.mean(positive < threshold))
    eer_threshold = threshold
    eer = float((far + frr) / 2.0)
    thresholds = np.linspace(0.0, 1.0, 1001)
    eer_difference = float("inf")
    for candidate in thresholds:
        candidate_far = float(np.mean(negative >= candidate))
        candidate_frr = float(np.mean(positive < candidate))
        difference = abs(candidate_far - candidate_frr)
        if difference < eer_difference:
            eer_difference = difference
            eer = float((candidate_far + candidate_frr) / 2.0)
            eer_threshold = float(candidate)
    return {
        "far": far,
        "frr": frr,
        "eer": eer,
        "threshold": threshold,
        "eer_threshold": eer_threshold,
    }


def compute_roc(
    positive_scores: list[float],
    negative_scores: list[float],
) -> list[dict]:
    """Exact empirical ROC: one point per observed score, plus endpoints."""
    positive, negative = _scores(positive_scores, negative_scores)
    return [
        {
            "threshold": threshold,
            "far": float(np.mean(negative >= threshold)),
            "tpr": float(np.mean(positive >= threshold)),
        }
        for threshold in _thresholds(positive, negative)
    ]


def compute_gated_roc(
    positive_face: list[float], positive_fingerprint: list[float],
    negative_face: list[float], negative_fingerprint: list[float],
    weight: float, face_threshold: float, fingerprint_threshold: float,
) -> list[dict]:
    """ROC for the actual AND decision, sweeping only the fusion threshold.

    The two per-modality thresholds remain fixed at their validation values.
    Consequently the curve need not reach (1, 1).
    """
    pf, nf = _scores(positive_face, negative_face)
    pp, np_ = _scores(positive_fingerprint, negative_fingerprint)
    if len(pf) != len(pp) or len(nf) != len(np_):
        raise ValueError("Face/fingerprint trials are not paired")
    positive_final = weight * pf + (1 - weight) * pp
    negative_final = weight * nf + (1 - weight) * np_
    positive_gate = (pf >= face_threshold) & (pp >= fingerprint_threshold)
    negative_gate = (nf >= face_threshold) & (np_ >= fingerprint_threshold)
    return [
        {
            "threshold": threshold,
            "far": float(np.mean(negative_gate & (negative_final >= threshold))),
            "tpr": float(np.mean(positive_gate & (positive_final >= threshold))),
        }
        for threshold in _thresholds(positive_final, negative_final)
    ]


def eer_from_roc(rows: list[dict]) -> float | None:
    """Interpolate the crossing FAR == FRR (= 1 - TPR).

    If a constrained ROC never crosses, EER is undefined; do not report an
    average at the deployed threshold as though it were EER.
    """
    for left, right in zip(rows, rows[1:]):
        left_diff = left["far"] + left["tpr"] - 1
        right_diff = right["far"] + right["tpr"] - 1
        if abs(left_diff) < 1e-12:
            return float(left["far"])
        if left_diff <= 0 <= right_diff and right_diff != left_diff:
            fraction = -left_diff / (right_diff - left_diff)
            return float(left["far"] + fraction * (right["far"] - left["far"]))
    if rows and abs(rows[-1]["far"] + rows[-1]["tpr"] - 1) < 1e-12:
        return float(rows[-1]["far"])
    return None


def calculate_far_frr_eer(
    positive_scores: list[float],
    negative_scores: list[float],
    threshold: float,
) -> dict:
    positive, negative = _scores(positive_scores, negative_scores)
    return {
        "far": float(np.mean(negative >= threshold)),
        "frr": float(np.mean(positive < threshold)),
        "eer": eer_from_roc(compute_roc(positive_scores, negative_scores)),
        "threshold": threshold,
    }


def calculate_gated_metrics(
    positive_face: list[float], positive_fingerprint: list[float],
    negative_face: list[float], negative_fingerprint: list[float],
    *, weight: float, face_threshold: float, fingerprint_threshold: float,
    fusion_threshold: float,
) -> dict:
    roc = compute_gated_roc(
        positive_face, positive_fingerprint, negative_face,
        negative_fingerprint, weight, face_threshold, fingerprint_threshold,
    )
    positive = np.asarray(positive_face) >= face_threshold
    positive &= np.asarray(positive_fingerprint) >= fingerprint_threshold
    positive &= (
        weight * np.asarray(positive_face) + (1 - weight) * np.asarray(positive_fingerprint)
    ) >= fusion_threshold
    negative = np.asarray(negative_face) >= face_threshold
    negative &= np.asarray(negative_fingerprint) >= fingerprint_threshold
    negative &= (
        weight * np.asarray(negative_face) + (1 - weight) * np.asarray(negative_fingerprint)
    ) >= fusion_threshold
    return {
        "far": float(np.mean(negative)),
        "frr": float(np.mean(~positive)),
        "eer": eer_from_roc(roc),
        "threshold": fusion_threshold,
        "face_threshold": face_threshold,
        "fingerprint_threshold": fingerprint_threshold,
    }
