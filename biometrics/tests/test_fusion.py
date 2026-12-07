import pytest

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
    assert make_decision(0.92, 0.97, 0.945) == "accepted"


def test_rejects_weak_modality_with_calibrated_defaults():
    # Une modalité faible est refusée même si la fusion semble suffisante.
    assert make_decision(0.40, 0.97, 0.685) == "rejected"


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
