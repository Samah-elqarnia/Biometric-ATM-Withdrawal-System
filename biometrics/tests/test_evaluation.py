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


# ---- L3: additive scenario "degraded_conditions" -----------------------------------------
from biometrics.evaluation.experiments import (  # noqa: E402
    DEGRADATION_SEED, degrade_capture, run_degraded_conditions,
)

_THRESHOLDS = {"weight": FUSION_WEIGHT, "face": FACE_THRESHOLD,
               "fingerprint": FINGERPRINT_THRESHOLD, "fusion": FUSION_THRESHOLD}


@pytest.fixture(scope="module")
def small_dataset():
    return build_dataset(n_identities=8)


@pytest.fixture(scope="module")
def degraded_small(small_dataset):
    return run_degraded_conditions(small_dataset, 4, _THRESHOLDS)


def test_degraded_conditions_same_seed_is_identical(small_dataset, degraded_small):
    again = run_degraded_conditions(small_dataset, 4, _THRESHOLDS, seed=DEGRADATION_SEED)
    assert again == degraded_small


def test_degraded_conditions_different_seed_changes_the_noise_scores(small_dataset, degraded_small):
    other = run_degraded_conditions(small_dataset, 4, _THRESHOLDS, seed=DEGRADATION_SEED + 1)
    assert other != degraded_small
    assert other["seed"] == DEGRADATION_SEED + 1
    # Deterministic degradations (blur, occlusion, contrast) do not depend on the seed.
    assert other["face"]["blur"] == degraded_small["face"]["blur"]
    assert other["face"]["occlusion"] == degraded_small["face"]["occlusion"]
    assert other["fingerprint"]["low_contrast"] == degraded_small["fingerprint"]["low_contrast"]
    assert other["face"]["noise"] != degraded_small["face"]["noise"]


def test_degraded_conditions_structure(degraded_small):
    d = degraded_small
    assert set(d) >= {"note", "seed", "thresholds_used", "degradations", "baseline_clean",
                      "face", "fingerprint", "fusion", "impostor_sampling_seed", "trials"}
    assert "synthetic" in d["note"].lower()
    assert d["thresholds_used"] == _THRESHOLDS
    assert set(d["face"]) == {"noise", "blur", "occlusion"}
    assert set(d["fingerprint"]) == {"noise", "low_contrast"}
    assert all(len(levels) >= 3 for kind in (d["face"], d["fingerprint"])
               for levels in kind.values())
    assert set(d["fusion"]) == {"face_degraded_fingerprint_clean",
                                "fingerprint_degraded_face_clean",
                                "both_noise_same_level_index"}
    entry = d["face"]["blur"][0]
    assert set(entry) >= {
        "genuine_probes", "genuine_acquired", "impostor_probes", "impostor_acquired",
        "quality_rejected_genuine", "quality_rejected_impostor", "fta_rate", "far", "frr",
        "frr_including_fta", "far_over_all_probes", "eer", "quality_rejection_reasons",
    }
    for modality in ("face", "fingerprint"):
        for levels in d[modality].values():
            for level in levels:
                assert level["genuine_acquired"] + level["quality_rejected_genuine"] == (
                    level["genuine_probes"])
                assert level["impostor_acquired"] + level["quality_rejected_impostor"] == (
                    level["impostor_probes"])


def test_degraded_baseline_matches_the_protocol_without_degradation(small_dataset, degraded_small):
    protocol = run_protocol(small_dataset, 4)
    for modality in ("face", "fingerprint", "fusion"):
        base = degraded_small["baseline_clean"][modality]
        # Thresholds are the validation-selected ones in the protocol; compare only if equal.
        if protocol["thresholds"] == _THRESHOLDS:
            assert base["far"] == protocol["test"][modality]["far"]
            assert base["frr"] == protocol["test"][modality]["frr"]
        assert base["fta_rate"] == 0.0 and base["frr_including_fta"] == base["frr"]


def test_degraded_extreme_low_contrast_is_counted_as_failure_to_acquire(degraded_small):
    entry = degraded_small["fingerprint"]["low_contrast"][-1]
    assert entry["contrast_factor"] == 0.05
    assert entry["fta_rate"] == 1.0
    assert entry["far"] is None and entry["frr"] is None and entry["eer"] is None
    assert entry["frr_including_fta"] == 1.0
    assert entry["quality_rejection_reasons"]["fingerprint:LowImageQualityError"] > 0


def test_degrade_capture_touches_only_the_requested_pixels():
    import numpy as np
    from io import BytesIO
    from PIL import Image
    original = generate_capture(100, 1000, "face")
    out = degrade_capture(original, "occlusion", 0.25, np.random.default_rng(0))
    a = np.asarray(Image.open(BytesIO(original)))
    b = np.asarray(Image.open(BytesIO(out)))
    changed = (a != b)
    assert 0.0 < changed.mean() <= 0.25 + 1e-9
    assert not changed[:64].any()  # occlusion box starts at row 64
    with pytest.raises(ValueError):
        degrade_capture(original, "unknown", 1.0, np.random.default_rng(0))


def test_committed_metrics_contain_the_degraded_conditions_block_additively():
    file = Path(__file__).resolve().parents[1] / "evaluation/results/metrics.json"
    report = json.loads(file.read_text(encoding="utf-8"))
    block = report["degraded_conditions"]
    assert block["seed"] == DEGRADATION_SEED
    assert block["thresholds_used"] == {
        "weight": FUSION_WEIGHT, "face": FACE_THRESHOLD,
        "fingerprint": FINGERPRINT_THRESHOLD, "fusion": FUSION_THRESHOLD,
    }
    assert "synthetic" in block["note"].lower()
    # The protocol keys and the clean baseline of the scenario agree.
    for modality in ("face", "fingerprint", "fusion"):
        assert block["baseline_clean"][modality]["far"] == report["test_results"][modality]["far"]
        assert block["baseline_clean"][modality]["frr"] == report["test_results"][modality]["frr"]
    assert "legacy_single_modality_olivetti_socofing" in report


def test_build_results_payload_without_scenario_has_no_degraded_key(small_dataset):
    payload = build_results_payload(run_protocol(small_dataset, 4))
    assert "degraded_conditions" not in payload
