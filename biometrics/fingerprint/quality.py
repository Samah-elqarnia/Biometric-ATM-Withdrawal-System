"""Contrôle qualité fondé sur les crêtes.

Une image est lisible si (1) une part suffisante de son énergie se trouve dans la bande
de fréquences des crêtes et (2) l'orientation locale de cette bande est cohérente
(champ d'orientation régulier). Bruit blanc ou lissé (orientation incohérente), dégradé
lisse et image plate (pas d'énergie dans la bande) échouent. La sélectivité du banc de
Gabor est calculée à titre indicatif mais ne sert pas de critère : sa marge entre bruit
et crêtes est trop étroite pour être un critère fiable.
"""
import numpy as np
from scipy import ndimage

from biometrics.errors import FingerprintUnreadableError
from .enhancement import bandpass, best_period, orientation_field

# Seuils du contrôle (voir docs / README fingerprint pour les mesures qui les justifient).
# Chaque seuil est le milieu de l'écart mesuré entre les cas à refuser et les cas à accepter
# (dégradés <= 0.01 contre bruit blanc >= 0.17 pour l'énergie de bande ; bruit <= 0.37 contre
# crêtes >= 0.60 pour la cohérence), fixé avant de regarder les taux d'acceptation.
MIN_BAND_ENERGY_RATIO = 0.10
MIN_ORIENTATION_COHERENCE = 0.50


def ridge_quality_metrics(image: np.ndarray) -> dict:
    image = np.asarray(image, dtype=np.float32)
    total = float(image.var())
    if total < 1e-8:
        return {"band_energy_ratio": 0.0, "orientation_coherence": 0.0,
                "gabor_selectivity": 0.0}
    band = bandpass(image)
    band_ratio = float(band.var()) / total
    _, coherence = orientation_field(image)
    weight = ndimage.gaussian_filter(band ** 2, 8.0, mode="reflect")
    mean_coherence = float((coherence * weight).sum() / (weight.sum() + 1e-12))
    _, responses, _ = best_period(image)
    # Sélectivité : écart entre la meilleure orientation et la moyenne des orientations,
    # rapporté à la meilleure ; ~0 pour une texture sans direction privilégiée.
    peak = np.abs(responses).max(axis=0)
    mean = np.abs(responses).mean(axis=0)
    selectivity = float(((peak - mean) * weight).sum() / ((peak * weight).sum() + 1e-12))
    return {"band_energy_ratio": band_ratio, "orientation_coherence": mean_coherence,
            "gabor_selectivity": selectivity}


def assess_fingerprint_quality(image: np.ndarray) -> float:
    """Renvoie un score de qualité dans [0, 1] ou lève FingerprintUnreadableError."""
    metrics = ridge_quality_metrics(image)
    if (
        metrics["band_energy_ratio"] < MIN_BAND_ENERGY_RATIO
        or metrics["orientation_coherence"] < MIN_ORIENTATION_COHERENCE
    ):
        raise FingerprintUnreadableError("Fingerprint quality is too low")
    return float(metrics["orientation_coherence"])
