def normalize_score(score: float, minimum: float = -1.0, maximum: float = 1.0) -> float:
    if maximum <= minimum:
        raise ValueError("maximum must be greater than minimum")
    normalized = (float(score) - minimum) / (maximum - minimum)
    return max(0.0, min(1.0, normalized))
