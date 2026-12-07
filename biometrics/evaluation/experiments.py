"""Protocole d'évaluation : visage, empreinte et fusion.

Le protocole suit la spécification (docs/rapport/01_pipeline_evaluation) :

- jeu synthétique documenté d'identités simulées, chaque identité produit
  ses deux modalités (visage + empreinte) : aucune association artificielle
  entre une base visuelle et une base d'empreintes sans correspondance ;
- séparation validation / test par identité ;
- poids w et seuils Tv, Te, Tf choisis sur la validation (minimisation de
  |FAR - FRR|), puis évalués sur le jeu de test séparé ;
- FAR, FRR, EER et courbes ROC pour le visage seul, l'empreinte seule et
  la fusion, sur les mêmes essais appariés.

Exécution :

    python -m biometrics.evaluation.experiments

Les résultats écrits dans ``biometrics/evaluation/results`` (metrics.json et
courbes ROC au format JSON, sans images) sont versionnés ; les images
synthétiques ne sont jamais conservées.
"""

import json
from dataclasses import dataclass
from datetime import datetime, timezone
from io import BytesIO
from pathlib import Path

import numpy as np
from PIL import Image

from biometrics.config import (
    FACE_THRESHOLD,
    FINGERPRINT_THRESHOLD,
    FUSION_THRESHOLD,
    FUSION_WEIGHT,
    MODEL_VERSION,
)
from biometrics.evaluation.metrics import calculate_far_frr_eer, compute_roc
from biometrics.evaluation.roc_curve import write_roc_json
from biometrics.face.feature_extraction import extract_face_embedding
from biometrics.face.matching import match_embeddings
from biometrics.fingerprint.feature_extraction import extract_fingerprint_embedding
from biometrics.fingerprint.matching import match_fingerprints
from biometrics.fusion.score_fusion import fuse_scores

# --- Paramètres du protocole (documentés dans metrics.json) ----------------

N_IDENTITIES = 40
VALIDATION_IDENTITIES = 20
CAPTURES_PER_IDENTITY = 3  # 1 enrôlement + 2 probes
NEGATIVE_SAMPLES = 300  # paires négatives tirées par split
NEGATIVE_SEED = 2026  # graine fixe : protocole reproductible
THRESHOLD_GRID_POINTS = 201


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


# --- Génération du jeu synthétique -----------------------------------------


@dataclass
class SimulatedIdentity:
    """Une identité simulée avec ses deux modalités appariées."""

    identity_seed: int
    face_captures: list[bytes]
    fingerprint_captures: list[bytes]


def _base_pattern(rng: np.random.Generator, amplitude: float) -> np.ndarray:
    """Structure déterministe propre à une identité (grating + blobs)."""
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


def generate_capture(identity_seed: int, capture_seed: int, modality: str) -> bytes:
    """Génère une capture PNG synthétique (visage ou empreinte).

    Même ``identity_seed`` => même structure de base ; chaque capture ajoute
    un bruit propre. Les visages et empreintes d'une même identité sont
    appariés par construction (décalage de graine par modalité).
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
    base = _base_pattern(base_rng, amplitude)
    noise = noise_rng.normal(0.0, noise_sigma, size=(128, 128))
    array = np.clip(128.0 + base + noise, 0.0, 255.0).astype(np.uint8)
    output = BytesIO()
    Image.fromarray(array, mode="L").save(output, format="PNG")
    return output.getvalue()


def build_dataset(
    n_identities: int = N_IDENTITIES,
    captures_per_identity: int = CAPTURES_PER_IDENTITY,
) -> list[SimulatedIdentity]:
    """Construit le jeu d'identités simulées (déterministe)."""
    identities: list[SimulatedIdentity] = []
    for index in range(n_identities):
        identity_seed = 100 + index
        face_captures = []
        fingerprint_captures = []
        for capture in range(captures_per_identity):
            capture_seed = 1000 + index * 10 + capture
            face_captures.append(
                generate_capture(identity_seed, capture_seed, "face")
            )
            fingerprint_captures.append(
                generate_capture(identity_seed, capture_seed, "fingerprint")
            )
        identities.append(
            SimulatedIdentity(
                identity_seed=identity_seed,
                face_captures=face_captures,
                fingerprint_captures=fingerprint_captures,
            )
        )
    return identities


# --- Collecte des scores ----------------------------------------------------


def _modality_embeddings(
    identities: list[SimulatedIdentity],
    modality: str,
) -> list[list[np.ndarray]]:
    extractor = (
        extract_face_embedding if modality == "face" else extract_fingerprint_embedding
    )
    embeddings = []
    for identity in identities:
        captures = (
            identity.face_captures
            if modality == "face"
            else identity.fingerprint_captures
        )
        embeddings.append([extractor(capture) for capture in captures])
    return embeddings


def _score_pair(first: np.ndarray, second: np.ndarray, modality: str) -> float:
    matcher = match_embeddings if modality == "face" else match_fingerprints
    return matcher(first, second)


def collect_modality_scores(
    identities: list[SimulatedIdentity],
    modality: str,
) -> tuple[list[float], list[float]]:
    """Scores appariés (positifs) et non appariés (négatifs) d'une modalité."""
    embeddings = _modality_embeddings(identities, modality)
    positives: list[float] = []
    for identity_embeddings in embeddings:
        enrolled = identity_embeddings[0]
        for probe in identity_embeddings[1:]:
            positives.append(_score_pair(enrolled, probe, modality))

    rng = np.random.default_rng(NEGATIVE_SEED)
    negatives: list[float] = []
    count = len(embeddings)
    for _ in range(NEGATIVE_SAMPLES):
        first, second = rng.choice(count, size=2, replace=False)
        first_capture = int(rng.integers(len(embeddings[first])))
        second_capture = int(rng.integers(len(embeddings[second])))
        negatives.append(
            _score_pair(
                embeddings[first][first_capture],
                embeddings[second][second_capture],
                modality,
            )
        )
    return positives, negatives


def collect_fusion_scores(
    identities: list[SimulatedIdentity],
    weight: float = FUSION_WEIGHT,
) -> tuple[list[float], list[float]]:
    """Scores de fusion sur les mêmes essais appariés que les modalités.

    Essais positifs : visage et empreinte de la même identité.
    Essais négatifs : visage d'une identité, empreinte d'une autre.
    """
    face_positives, face_negatives = collect_modality_scores(identities, "face")
    fingerprint_positives, fingerprint_negatives = collect_modality_scores(
        identities, "fingerprint"
    )
    if not (len(face_positives) == len(fingerprint_positives)):
        raise ValueError("Essais appariés visage/empreinte incohérents")
    positives = [
        fuse_scores(face_score, fingerprint_score, weight)
        for face_score, fingerprint_score in zip(
            face_positives, fingerprint_positives, strict=True
        )
    ]
    negatives = [
        fuse_scores(face_score, fingerprint_score, weight)
        for face_score, fingerprint_score in zip(
            face_negatives, fingerprint_negatives, strict=True
        )
    ]
    return positives, negatives


# --- Choix des seuils sur la validation -------------------------------------


def select_threshold(
    positive_scores: list[float],
    negative_scores: list[float],
) -> float:
    """Seuil minimisant |FAR - FRR| sur la grille [0, 1]."""
    positives = np.asarray(positive_scores, dtype=np.float64)
    negatives = np.asarray(negative_scores, dtype=np.float64)
    best_gap: float | None = None
    best_threshold = 0.0
    for threshold in np.linspace(0.0, 1.0, THRESHOLD_GRID_POINTS):
        far = float(np.mean(negatives >= threshold))
        frr = float(np.mean(positives < threshold))
        gap = abs(far - frr)
        if best_gap is None or gap < best_gap:
            best_gap = gap
            best_threshold = float(threshold)
    return best_threshold


# --- Protocole complet -------------------------------------------------------


def run_protocol() -> dict:
    """Exécute le protocole complet : validation puis test."""
    dataset = build_dataset()
    validation = dataset[:VALIDATION_IDENTITIES]
    test = dataset[VALIDATION_IDENTITIES:]

    validation_scores = {
        "face": collect_modality_scores(validation, "face"),
        "fingerprint": collect_modality_scores(validation, "fingerprint"),
    }
    validation_scores["fusion"] = collect_fusion_scores(validation, FUSION_WEIGHT)

    thresholds = {
        "weight": FUSION_WEIGHT,
        "face": select_threshold(*validation_scores["face"]),
        "fingerprint": select_threshold(*validation_scores["fingerprint"]),
        "fusion": select_threshold(*validation_scores["fusion"]),
    }

    test_scores = {
        "face": collect_modality_scores(test, "face"),
        "fingerprint": collect_modality_scores(test, "fingerprint"),
    }
    test_scores["fusion"] = collect_fusion_scores(test, FUSION_WEIGHT)

    results = {}
    roc = {}
    for modality in ("face", "fingerprint", "fusion"):
        positives, negatives = test_scores[modality]
        results[modality] = calculate_far_frr_eer(
            positives,
            negatives,
            thresholds[modality],
        )
        roc[modality] = compute_roc(positives, negatives)

    validation_summary = {}
    for modality in ("face", "fingerprint", "fusion"):
        positives, negatives = validation_scores[modality]
        validation_summary[modality] = {
            "positive_trials": len(positives),
            "negative_trials": len(negatives),
            "selected_threshold": thresholds[modality],
        }

    return {
        "thresholds": thresholds,
        "validation": validation_summary,
        "test": results,
        "roc": roc,
    }


def build_results_payload(protocol: dict) -> dict:
    return {
        "status": "executed",
        "executed_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "model_version": MODEL_VERSION,
        "dataset": {
            "type": "synthetic-demo",
            "note": (
                "Jeu synthétique de démonstration : identités simulées avec "
                "structure de base propre et bruit par capture. Visage et "
                "empreinte d'une même identité sont appariés par "
                "construction. Aucune donnée biométrique réelle."
            ),
            "identities": N_IDENTITIES,
            "validation_identities": VALIDATION_IDENTITIES,
            "test_identities": N_IDENTITIES - VALIDATION_IDENTITIES,
            "captures_per_identity": CAPTURES_PER_IDENTITY,
            "negative_samples_per_split": NEGATIVE_SAMPLES,
            "negative_sampling_seed": NEGATIVE_SEED,
            "split": "par identité, sans chevauchement",
        },
        "threshold_selection": {
            "method": "minimisation de |FAR - FRR| sur la grille [0, 1]",
            "split": "validation",
            "weight": protocol["thresholds"]["weight"],
            "face": protocol["thresholds"]["face"],
            "fingerprint": protocol["thresholds"]["fingerprint"],
            "fusion": protocol["thresholds"]["fusion"],
        },
        "test_results": protocol["test"],
        "roc_files": [
            "results/roc_face.json",
            "results/roc_fingerprint.json",
            "results/roc_fusion.json",
        ],
        "limitations": [
            "Résultats issus d'un jeu synthétique : ils valident le protocole, "
            "pas la performance d'un modèle de production.",
            "Pas d'évaluation de vivacité (photo, vidéo, faux doigt).",
            "EER calculé comme (FAR + FRR) / 2 au seuil retenu, cf. metrics.py.",
        ],
        "initial_thresholds": {
            "face": FACE_THRESHOLD,
            "fingerprint": FINGERPRINT_THRESHOLD,
            "fusion": FUSION_THRESHOLD,
        },
    }


def main() -> None:
    protocol = run_protocol()
    payload = build_results_payload(protocol)

    results_dir = Path(__file__).resolve().parent / "results"
    results_dir.mkdir(parents=True, exist_ok=True)
    (results_dir / "metrics.json").write_text(
        json.dumps(payload, indent=2, ensure_ascii=False) + "\n",
        encoding="utf-8",
    )
    for modality in ("face", "fingerprint", "fusion"):
        write_roc_json(protocol["roc"][modality], str(results_dir / f"roc_{modality}.json"))

    print("Évaluation terminée (jeu synthétique de démonstration)")
    print(f"Seuils retenus (validation) : w={payload['threshold_selection']['weight']}")
    for modality in ("face", "fingerprint", "fusion"):
        result = payload["test_results"][modality]
        print(
            f"  {modality:12s} seuil={result['threshold']:.3f} "
            f"FAR={result['far']:.4f} FRR={result['frr']:.4f} EER={result['eer']:.4f}"
        )
    print(f"Résultats écrits dans {results_dir}")


if __name__ == "__main__":
    main()
