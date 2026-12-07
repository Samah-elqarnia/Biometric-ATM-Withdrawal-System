"""Helpers for the biometric evaluation protocol."""

from biometrics.evaluation.metrics import calculate_far_frr_eer, compute_roc


def evaluate_split(
    positive_scores: list[float],
    negative_scores: list[float],
    threshold: float,
) -> dict:
    metrics = calculate_far_frr_eer(
        positive_scores,
        negative_scores,
        threshold,
    )
    metrics["roc"] = compute_roc(positive_scores, negative_scores)
    return metrics
