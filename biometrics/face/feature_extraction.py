import json

import numpy as np

from biometrics.config import FACE_TEMPLATE_VERSION
from biometrics.errors import InvalidTemplateError
from .detection import validate_face_region
from .preprocessing import preprocess_face


GRID = 8
CELL = 128 // GRID
UNIFORM_BINS = 59
LBP_SIZE = GRID * GRID * UNIFORM_BINS  # 3776
HOG_BINS = 9
HOG_SIZE = (GRID - 1) ** 2 * 4 * HOG_BINS  # 1764
EMBEDDING_SIZE = LBP_SIZE + HOG_SIZE  # 5540
# (row, column) offsets of the 8 neighbours at radius 1, clockwise from the top-left.
_NEIGHBOURS = ((-1, -1), (-1, 0), (-1, 1), (0, 1), (1, 1), (1, 0), (1, -1), (0, -1))


def _uniform_lookup() -> np.ndarray:
    """Map the 256 LBP codes to 59 labels: 58 uniform patterns, one shared 'other' label."""
    lookup = np.empty(256, dtype=np.int64)
    next_label = 0
    for code in range(256):
        bits = [(code >> i) & 1 for i in range(8)]
        transitions = sum(bits[i] != bits[(i + 1) % 8] for i in range(8))
        if transitions <= 2:
            lookup[code] = next_label
            next_label += 1
        else:
            lookup[code] = UNIFORM_BINS - 1
    assert next_label == UNIFORM_BINS - 1
    return lookup


_UNIFORM = _uniform_lookup()


def lbp_descriptor(image: np.ndarray) -> np.ndarray:
    """Uniform-LBP histograms over an 8 x 8 grid of cells (64 x 59 = 3776 values).

    A LBP code only keeps the sign of the difference between a pixel and its 8
    neighbours, then each 16 x 16 cell keeps a histogram of the codes: the position of
    the pixels inside a cell and their grey levels are discarded, so the image is not
    rebuilt from the descriptor. Each cell histogram is L1-normalised then square-rooted
    (Hellinger), and the whole vector is L2-normalised.
    """
    padded = np.pad(np.asarray(image, dtype=np.float32), 1, mode="edge")
    centre = padded[1:-1, 1:-1]
    codes = np.zeros(centre.shape, dtype=np.int64)
    for bit, (dy, dx) in enumerate(_NEIGHBOURS):
        neighbour = padded[1 + dy:1 + dy + 128, 1 + dx:1 + dx + 128]
        codes |= (neighbour >= centre).astype(np.int64) << bit
    labels = _UNIFORM[codes]
    cells = np.zeros((GRID, GRID, UNIFORM_BINS), dtype=np.float64)
    for row in range(GRID):
        for column in range(GRID):
            block = labels[row * CELL:(row + 1) * CELL, column * CELL:(column + 1) * CELL]
            cells[row, column] = np.bincount(block.ravel(), minlength=UNIFORM_BINS)
    cells /= cells.sum(axis=2, keepdims=True)
    vector = np.sqrt(cells).reshape(-1)
    return vector / np.linalg.norm(vector)


def hog_descriptor(image: np.ndarray) -> np.ndarray:
    """HOG: 9 unsigned orientation bins per 16 x 16 cell (soft-binned gradient magnitude),
    2 x 2-cell blocks with stride one cell (7 x 7 blocks x 36 = 1764), each block L2-normalised,
    then the whole vector L2-normalised. Like LBP it keeps statistics, not pixels."""
    array = np.asarray(image, dtype=np.float32)
    gx, gy = np.zeros_like(array), np.zeros_like(array)
    gx[:, 1:-1] = array[:, 2:] - array[:, :-2]
    gy[1:-1, :] = array[2:, :] - array[:-2, :]
    magnitude = np.hypot(gx, gy)
    position = np.mod(np.arctan2(gy, gx), np.pi) / (np.pi / HOG_BINS) - 0.5
    low = np.floor(position).astype(np.int64)
    high_weight = position - low
    low %= HOG_BINS
    high = (low + 1) % HOG_BINS
    cells = np.zeros((GRID, GRID, HOG_BINS), dtype=np.float64)
    for row in range(GRID):
        for column in range(GRID):
            window = (slice(row * CELL, (row + 1) * CELL), slice(column * CELL, (column + 1) * CELL))
            weight = high_weight[window].ravel()
            mag = magnitude[window].ravel()
            cells[row, column] = (
                np.bincount(low[window].ravel(), mag * (1.0 - weight), HOG_BINS)
                + np.bincount(high[window].ravel(), mag * weight, HOG_BINS)
            )
    blocks = []
    for row in range(GRID - 1):
        for column in range(GRID - 1):
            block = cells[row:row + 2, column:column + 2].ravel()
            blocks.append(block / np.sqrt(float(block @ block) + 1e-6))
    vector = np.concatenate(blocks)
    return vector / np.linalg.norm(vector)


def face_descriptor(image: np.ndarray) -> np.ndarray:
    """LBP (3776) then HOG (1764), each L2-normalised and scaled by 1/sqrt(2): 5540 values."""
    vector = np.concatenate([lbp_descriptor(image), hog_descriptor(image)]) / np.sqrt(2.0)
    return np.round(vector, 6).astype(np.float32)


def extract_face_embedding(face_image: bytes) -> np.ndarray:
    image = preprocess_face(face_image)
    image = validate_face_region(image)
    return face_descriptor(image)


def serialize_face_template(face_image: bytes) -> bytes:
    embedding = extract_face_embedding(face_image)
    payload = {
        "type": "face",
        "model_version": FACE_TEMPLATE_VERSION,
        "embedding": [round(float(value), 6) for value in embedding],
    }
    return json.dumps(payload, separators=(",", ":")).encode("utf-8")


def deserialize_face_template(template: bytes) -> np.ndarray:
    try:
        payload = json.loads(bytes(template).decode("utf-8"))
    except Exception as exc:
        raise InvalidTemplateError("Invalid face template") from exc
    if not isinstance(payload, dict) or payload.get("type") != "face" or (
        payload.get("model_version") != FACE_TEMPLATE_VERSION
    ) or "embedding" not in payload:
        raise InvalidTemplateError("Invalid face template structure")
    try:
        embedding = np.asarray(payload["embedding"], dtype=np.float32)
    except (TypeError, ValueError, OverflowError) as exc:
        raise InvalidTemplateError("Invalid face embedding") from exc
    if embedding.ndim != 1 or embedding.size != EMBEDDING_SIZE or not np.isfinite(embedding).all():
        raise InvalidTemplateError("Invalid face embedding")
    return embedding
