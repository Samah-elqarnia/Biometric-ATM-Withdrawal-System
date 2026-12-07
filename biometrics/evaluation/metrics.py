import numpy as np


def calculate_far_frr_eer(
    positive_scores: list[float],
    negative_scores: list[float],
    threshold: float,
) -> dict:
    positive = np.asarray(positive_scores, dtype=np.float64)
    negative = np.asarray(negative_scores, dtype=np.float64)
    if positive.size == 0 or negative.size == 0:
        raise ValueError("Positive and negative scores are required")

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
    points: int = 101,
) -> list[dict]:
    positive = np.asarray(positive_scores, dtype=np.float64)
    negative = np.asarray(negative_scores, dtype=np.float64)
    if positive.size == 0 or negative.size == 0:
        raise ValueError("Positive and negative scores are required")

    thresholds = np.linspace(0.0, 1.0, points)
    rows = []
    for threshold in thresholds:
        far = float(np.mean(negative >= threshold))
        tpr = float(np.mean(positive >= threshold))
        rows.append({"threshold": float(threshold), "far": far, "tpr": tpr})
    return rows
