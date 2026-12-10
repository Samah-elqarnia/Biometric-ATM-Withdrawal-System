"""Filtrage médian et amélioration des crêtes (banc de filtres de Gabor), numpy/scipy.

Toutes les fonctions sont déterministes : aucune graine, aucun état global.
"""
import numpy as np
from scipy import ndimage, signal

MEDIAN_SIZE = 3
# Périodes de crête candidates (pixels, image 128x128) et nombre d'orientations.
RIDGE_PERIODS = (6.0, 8.0, 10.0, 13.0, 17.0, 22.0)
N_ORIENTATIONS = 8
# Bande passante « crête » : différence de gaussiennes (lissage du bruit / retrait du fond).
BAND_SIGMA_LOW = 1.5
BAND_SIGMA_HIGH = 8.0
# Lissage du tenseur de structure (échelle d'un bloc de crêtes).
TENSOR_SIGMA = 8.0


def median_filter(image: np.ndarray) -> np.ndarray:
    """Médian 3x3 : retire le bruit impulsionnel en conservant les contours des crêtes."""
    return ndimage.median_filter(
        np.asarray(image, dtype=np.float32), size=MEDIAN_SIZE, mode="reflect"
    )


def bandpass(image: np.ndarray) -> np.ndarray:
    image = np.asarray(image, dtype=np.float32)
    return (ndimage.gaussian_filter(image, BAND_SIGMA_LOW, mode="reflect")
            - ndimage.gaussian_filter(image, BAND_SIGMA_HIGH, mode="reflect"))


def orientation_field(image: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    """Orientation locale des crêtes (radians, [0, pi)) et cohérence [0, 1] par pixel."""
    band = bandpass(image)
    gy, gx = np.gradient(band)
    jxx = ndimage.gaussian_filter(gx * gx, TENSOR_SIGMA, mode="reflect")
    jyy = ndimage.gaussian_filter(gy * gy, TENSOR_SIGMA, mode="reflect")
    jxy = ndimage.gaussian_filter(gx * gy, TENSOR_SIGMA, mode="reflect")
    trace = jxx + jyy
    coherence = np.sqrt((jxx - jyy) ** 2 + 4.0 * jxy ** 2) / (trace + 1e-12)
    # gradient perpendiculaire à la crête
    gradient_angle = 0.5 * np.arctan2(2.0 * jxy, jxx - jyy)
    ridge_angle = np.mod(gradient_angle + np.pi / 2.0, np.pi)
    return ridge_angle.astype(np.float32), np.clip(coherence, 0.0, 1.0).astype(np.float32)


def gabor_kernel(period: float, ridge_angle: float) -> np.ndarray:
    """Noyau de Gabor réel, moyenne nulle, dont les crêtes sont parallèles à `ridge_angle`."""
    sigma = 0.5 * period
    radius = int(np.ceil(2.5 * sigma))
    yy, xx = np.mgrid[-radius:radius + 1, -radius:radius + 1].astype(np.float32)
    # axe de modulation perpendiculaire à la direction de la crête
    normal = xx * -np.sin(ridge_angle) + yy * np.cos(ridge_angle)
    kernel = np.exp(-(xx ** 2 + yy ** 2) / (2.0 * sigma ** 2)) * np.cos(
        2.0 * np.pi * normal / period
    )
    kernel -= kernel.mean()
    return kernel / (np.abs(kernel).sum() + 1e-12)


def gabor_bank_responses(image: np.ndarray, period: float) -> np.ndarray:
    """Réponses (N_ORIENTATIONS, H, W) du banc à une période donnée."""
    image = np.asarray(image, dtype=np.float32)
    responses = []
    for index in range(N_ORIENTATIONS):
        angle = np.pi * index / N_ORIENTATIONS
        kernel = gabor_kernel(period, angle)
        pad = kernel.shape[0] // 2
        padded = np.pad(image, pad, mode="reflect")
        responses.append(signal.fftconvolve(padded, kernel, mode="valid"))
    return np.asarray(responses, dtype=np.float32)


def best_period(image: np.ndarray) -> tuple[float, np.ndarray, float]:
    """Période du banc de Gabor la plus énergétique ; renvoie (période, réponses, énergie)."""
    best = None
    for period in RIDGE_PERIODS:
        responses = gabor_bank_responses(image, period)
        energy = float(np.mean(np.max(responses, axis=0) ** 2))
        if best is None or energy > best[2]:
            best = (period, responses, energy)
    return best


def enhance_ridges(image: np.ndarray) -> np.ndarray:
    """Amélioration des crêtes : Gabor orienté par le champ d'orientation local."""
    angle, _ = orientation_field(image)
    _, responses, _ = best_period(image)
    index = np.rint(angle / (np.pi / N_ORIENTATIONS)).astype(int) % N_ORIENTATIONS
    enhanced = np.take_along_axis(responses, index[None, :, :], axis=0)[0]
    std = float(enhanced.std())
    return (enhanced / (std + 1e-8)).astype(np.float32)
