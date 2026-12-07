import numpy as np


def match_fingerprints(first: np.ndarray, second: np.ndarray) -> float:
    first = first.astype(np.float32).reshape(-1)
    second = second.astype(np.float32).reshape(-1)
    if first.size != second.size:
        raise ValueError("Fingerprint embedding dimensions differ")
    denominator = (float(np.linalg.norm(first)) * float(np.linalg.norm(second))) + 1e-8
    similarity = float(np.dot(first, second) / denominator)
    return float(max(0.0, min(1.0, (similarity + 1.0) / 2.0)))

