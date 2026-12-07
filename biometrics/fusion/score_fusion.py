def fuse_scores(face_score: float, fingerprint_score: float, weight: float = 0.50) -> float:
    if not 0.0 <= weight <= 1.0:
        raise ValueError("Fusion weight must be between 0 and 1")
    face_score = max(0.0, min(1.0, float(face_score)))
    fingerprint_score = max(0.0, min(1.0, float(fingerprint_score)))
    return weight * face_score + (1.0 - weight) * fingerprint_score
