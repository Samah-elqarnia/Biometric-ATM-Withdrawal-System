import csv
import json
from pathlib import Path

import pytest

from biometrics.evaluation.experiments import (
    build_dataset, build_results_payload, choose_parameters,
    collect_paired_trials, generate_capture, load_manifest, run_protocol,
)
from biometrics.evaluation.metrics import (
    calculate_far_frr_eer, calculate_gated_metrics, compute_gated_roc, compute_roc,
)
from biometrics.config import (
    FACE_THRESHOLD, FINGERPRINT_THRESHOLD, FUSION_THRESHOLD, FUSION_WEIGHT,
)
from biometrics.fusion.decision import make_decision
from biometrics.fusion.score_fusion import fuse_scores


def test_eer_uses_roc_crossing_not_operating_threshold_average():
    result = calculate_far_frr_eer([0.9, 0.4], [0.7, 0.2], threshold=0.8)
    assert result["far"] == 0
    assert result["frr"] == 0.5
    assert result["eer"] == 0.5  # at threshold 0.7, FAR == FRR
    roc = compute_roc([0.9], [0.1])
    assert roc[0]["far"] == 0
    assert roc[0]["tpr"] == 0
    assert roc[-1]["far"] == 1
    assert roc[-1]["tpr"] == 1


def test_committed_demo_thresholds_match_api_configuration():
    file = Path(__file__).resolve().parents[1] / "evaluation/results/metrics.json"
    report = json.loads(file.read_text(encoding="utf-8"))
    assert report["status"] == "synthetic_demonstration"
    assert report["threshold_selection"]["weight"] == FUSION_WEIGHT
    assert report["threshold_selection"]["face"] == FACE_THRESHOLD
    assert report["threshold_selection"]["fingerprint"] == FINGERPRINT_THRESHOLD
    assert report["threshold_selection"]["fusion"] == FUSION_THRESHOLD


def test_committed_metrics_isolate_the_legacy_olivetti_socofing_results():
    """S-064: the obsolete single-modality results no longer sit next to the current ones."""
    file = Path(__file__).resolve().parents[1] / "evaluation/results/metrics.json"
    report = json.loads(file.read_text(encoding="utf-8"))
    assert "face" not in report and "fingerprint" not in report
    legacy = report["legacy_single_modality_olivetti_socofing"]
    assert set(legacy) >= {"status", "note", "face", "fingerprint"}
    assert legacy["status"] == "obsolete"
    assert legacy["face"]["dataset"] == "Olivetti Faces"
    assert legacy["fingerprint"]["dataset"] == "SOCOFing"
    # The keys of the current protocol are untouched.
    assert set(report["test_results"]) == {"face", "fingerprint", "fusion"}
    assert report["threshold_selection"]["face"] == FACE_THRESHOLD


def test_fusion_roc_and_rates_use_three_threshold_decision():
    result = calculate_gated_metrics(
        [0.9], [0.99], [0.9], [0.8],
        weight=0.5, face_threshold=0.75,
        fingerprint_threshold=0.95, fusion_threshold=0.8,
    )
    assert result["far"] == 0
    assert result["frr"] == 0
    rows = compute_gated_roc([0.9], [0.99], [0.9], [0.8], 0.5, 0.75, 0.95)
    assert max(row["far"] for row in rows) == 0
    assert make_decision(0.9, 0.8, 0.85, 0.75, 0.95, 0.8) == "rejected"


def test_synthetic_trials_are_paired_and_reproducible():
    dataset = build_dataset(6)
    positive, negative = collect_paired_trials(dataset[:3])
    assert len(positive) == 6
    assert len(negative) == 300
    assert (positive, negative) == collect_paired_trials(dataset[:3])
    thresholds = choose_parameters(positive, negative)
    assert thresholds["weight"] in [round(i / 10, 1) for i in range(1, 10)]
    report = run_protocol(dataset, 3)
    assert report["test_trials"] == {"genuine": 6, "impostor": 300}
    metrics = report["test"]["fusion"]
    genuine, impostor = collect_paired_trials(dataset[3:])

    def accepted(trial):
        return make_decision(
            trial.face, trial.fingerprint,
            fuse_scores(trial.face, trial.fingerprint, report["thresholds"]["weight"]),
            report["thresholds"]["face"], report["thresholds"]["fingerprint"],
            report["thresholds"]["fusion"],
        ) == "accepted"

    assert metrics["far"] == pytest.approx(sum(map(accepted, impostor)) / 300)
    assert metrics["frr"] == pytest.approx(1 - sum(map(accepted, genuine)) / 6)
    payload = build_results_payload(report)
    assert payload["status"] == "synthetic_demonstration"
    assert "real" not in payload["dataset"]["type"]


def test_private_manifest_requires_provenance_and_identity_disjointness(tmp_path):
    rows = []
    for index in range(4):
        for modality in ("face", "fingerprint"):
            for capture in ("enrollment", "probe"):
                (tmp_path / f"{index}_{modality}_{capture}.png").write_bytes(
                    generate_capture(100 + index, 1 if capture == "enrollment" else 2, modality)
                )
        rows.append({
            "identity_id": f"private-{index}",
            "split": "validation" if index < 2 else "test",
            "face_enrollment": f"{index}_face_enrollment.png",
            "fingerprint_enrollment": f"{index}_fingerprint_enrollment.png",
            "face_probe": f"{index}_face_probe.png",
            "fingerprint_probe": f"{index}_fingerprint_probe.png",
        })
    manifest, provenance = tmp_path / "pairs.csv", tmp_path / "provenance.json"
    with manifest.open("w", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(handle, fieldnames=list(rows[0]))
        writer.writeheader()
        writer.writerows(rows)
    provenance.write_text(json.dumps({
        "origin": "locally generated fixture", "license": "test",
        "consent": True,
    }), encoding="utf-8")
    identities, count, metadata = load_manifest(manifest, provenance)
    assert len(identities) == 4 and count == 2
    assert metadata["type"] == "private-paired"
    provenance.write_text(json.dumps({
        "origin": "test", "license": "test", "consent": False,
    }), encoding="utf-8")
    with pytest.raises(ValueError, match="consent=true"):
        load_manifest(manifest, provenance)
    provenance.write_text(json.dumps({
        "origin": "locally generated fixture", "license": "test", "consent": True,
    }), encoding="utf-8")
    with manifest.open("a", encoding="utf-8") as handle:
        writer = csv.DictWriter(handle, fieldnames=list(rows[0]))
        writer.writerow({**rows[0], "split": "test"})
    with pytest.raises(ValueError, match="cross splits"):
        load_manifest(manifest, provenance)
