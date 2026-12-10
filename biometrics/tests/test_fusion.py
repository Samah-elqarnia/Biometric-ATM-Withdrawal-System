import math

import pytest

from biometrics.config import FACE_THRESHOLD, FINGERPRINT_THRESHOLD, FUSION_THRESHOLD
from biometrics.fusion.decision import make_decision
from biometrics.fusion.score_fusion import fuse_scores
from biometrics.fusion.score_normalization import normalize_score


def test_score_normalization():
    assert normalize_score(-1.0) == 0.0
    assert normalize_score(0.0) == 0.5
    assert normalize_score(1.0) == 1.0


def test_fusion_uses_configured_weight():
    assert fuse_scores(0.9, 0.7, 0.5) == pytest.approx(0.8)


def test_accepts_both_modalities_and_fusion():
    # Scores au-dessus des seuils calibrés (config.py, jeu de validation).
    assert make_decision(0.98, 0.99, 0.985) == "accepted"


def test_rejects_weak_modality_with_calibrated_defaults():
    # Une modalité faible est refusée même si la fusion semble suffisante.
    assert make_decision(0.95, 1.0, 0.975) == "rejected"


def test_rejects_weak_face_despite_good_fusion():
    assert make_decision(
        0.40,
        0.95,
        0.675,
        face_threshold=0.75,
        fingerprint_threshold=0.75,
        fusion_threshold=0.60,
    ) == "rejected"


def test_rejects_weak_fingerprint_despite_good_fusion():
    assert make_decision(
        0.95,
        0.40,
        0.675,
        face_threshold=0.75,
        fingerprint_threshold=0.75,
        fusion_threshold=0.60,
    ) == "rejected"


def test_decision_at_the_exact_thresholds_is_accepted():
    """Boundary: the rule is >=, so scores equal to Tv, Te and Tf are accepted."""
    assert make_decision(FACE_THRESHOLD, FINGERPRINT_THRESHOLD, FUSION_THRESHOLD) == "accepted"


@pytest.mark.parametrize("face, fingerprint, final", [
    (math.nextafter(FACE_THRESHOLD, 0), FINGERPRINT_THRESHOLD, FUSION_THRESHOLD),
    (FACE_THRESHOLD, math.nextafter(FINGERPRINT_THRESHOLD, 0), FUSION_THRESHOLD),
    (FACE_THRESHOLD, FINGERPRINT_THRESHOLD, math.nextafter(FUSION_THRESHOLD, 0)),
])
def test_decision_just_below_any_single_threshold_is_rejected(face, fingerprint, final):
    assert make_decision(face, fingerprint, final) == "rejected"
