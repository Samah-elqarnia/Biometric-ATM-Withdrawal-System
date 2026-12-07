from biometrics.config import (
    FACE_THRESHOLD,
    FINGERPRINT_THRESHOLD,
    FUSION_THRESHOLD,
)


def make_decision(
    face_score: float,
    fingerprint_score: float,
    final_score: float,
    face_threshold: float = FACE_THRESHOLD,
    fingerprint_threshold: float = FINGERPRINT_THRESHOLD,
    fusion_threshold: float = FUSION_THRESHOLD,
) -> str:
    accepted = (
        face_score >= face_threshold
        and fingerprint_score >= fingerprint_threshold
        and final_score >= fusion_threshold
    )
    return "accepted" if accepted else "rejected"
