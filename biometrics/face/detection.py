"""Face detection (R-057) and the legacy region check used with synthetic textures.

Detection uses the Haar cascades that ship inside the ``opencv-python-headless`` wheel
(Apache-2.0): nothing is downloaded and no model file is stored in the repository.
It is controlled by the environment variable ``FACE_DETECTION``:

* ``off`` (default): no detection. The synthetic demonstration data are textures, not
  faces, so a real detector would find nothing in them. The pixel pipeline is kept.
* ``required``: exactly one face must be found. Zero faces raise
  ``FaceNotDetectedError`` and two or more raise ``MultipleFacesError``.

A Haar cascade is a classical detector: frontal, roughly upright faces only, with false
positives and misses. It is not a liveness or presentation-attack check.
"""

import math
import os

import numpy as np

from biometrics.errors import FaceNotDetectedError, MultipleFacesError

DETECTION_ENV = "FACE_DETECTION"
MODES = ("off", "required")

# Detector parameters, fixed once before any measurement (OpenCV tutorial defaults).
SCALE_FACTOR = 1.1
MIN_NEIGHBORS = 5
MIN_FACE_RATIO = 0.10  # smallest accepted face side, relative to the shorter image side
MIN_FACE_PIXELS = 32
EYE_MIN_NEIGHBORS = 5
MAX_ALIGNMENT_DEGREES = 30.0  # larger apparent tilts are not trusted: crop only
CROP_MARGIN = 0.25  # fraction of the face box added on every side

_cascades: dict[str, object] = {}


def face_detection_mode() -> str:
    """Return 'off' (default) or 'required'; any other value is a configuration error."""
    value = os.getenv(DETECTION_ENV, "").strip().lower() or "off"
    if value not in MODES:
        raise ValueError(f"{DETECTION_ENV} must be one of {', '.join(MODES)}")
    return value


def _cascade(name: str):
    import cv2  # imported lazily: only needed when detection is enabled

    if name not in _cascades:
        classifier = cv2.CascadeClassifier(os.path.join(cv2.data.haarcascades, name))
        if classifier.empty():
            raise RuntimeError(f"OpenCV cascade {name} could not be loaded")
        _cascades[name] = classifier
    return _cascades[name]


def detect_faces(image: np.ndarray) -> list[tuple[int, int, int, int]]:
    """Return the face boxes (x, y, w, h) found in a 2-D uint8 grayscale image.

    Raises ``FaceNotDetectedError`` for no face and ``MultipleFacesError`` for two or more.
    """
    import cv2

    gray = np.ascontiguousarray(image, dtype=np.uint8)
    smallest = max(MIN_FACE_PIXELS, int(MIN_FACE_RATIO * min(gray.shape[:2])))
    boxes = _cascade("haarcascade_frontalface_default.xml").detectMultiScale(
        cv2.equalizeHist(gray), scaleFactor=SCALE_FACTOR, minNeighbors=MIN_NEIGHBORS,
        minSize=(smallest, smallest),
    )
    found = [tuple(int(v) for v in box) for box in boxes]
    if not found:
        raise FaceNotDetectedError("No face was detected in the image")
    if len(found) > 1:
        raise MultipleFacesError(f"{len(found)} faces were detected: exactly one is required")
    return found


def _eye_angle(gray: np.ndarray, box: tuple[int, int, int, int]) -> float | None:
    """Tilt in degrees from exactly two eyes (one per half of the upper face), else None."""
    import cv2

    x, y, w, h = box
    upper = np.ascontiguousarray(gray[y:y + int(0.6 * h), x:x + w])
    side = max(8, int(0.15 * w))
    eyes = _cascade("haarcascade_eye.xml").detectMultiScale(
        cv2.equalizeHist(upper), scaleFactor=1.1, minNeighbors=EYE_MIN_NEIGHBORS,
        minSize=(side, side),
    )
    centres = sorted((ex + ew / 2.0, ey + eh / 2.0) for ex, ey, ew, eh in eyes)
    if len(centres) != 2 or centres[0][0] >= w / 2.0 or centres[1][0] <= w / 2.0:
        return None
    angle = math.degrees(math.atan2(centres[1][1] - centres[0][1],
                                    centres[1][0] - centres[0][0]))
    return angle if abs(angle) <= MAX_ALIGNMENT_DEGREES else None


def crop_and_align(gray: np.ndarray, box: tuple[int, int, int, int]) -> np.ndarray:
    """Level the eyes when two are found (rotation about the face centre), then crop."""
    import cv2

    x, y, w, h = box
    angle = _eye_angle(gray, box)
    if angle is not None:
        centre = (x + w / 2.0, y + h / 2.0)
        matrix = cv2.getRotationMatrix2D(centre, angle, 1.0)
        gray = cv2.warpAffine(gray, matrix, (gray.shape[1], gray.shape[0]),
                              flags=cv2.INTER_LINEAR, borderMode=cv2.BORDER_REPLICATE)
    margin_x, margin_y = int(CROP_MARGIN * w), int(CROP_MARGIN * h)
    left, top = max(0, x - margin_x), max(0, y - margin_y)
    right = min(gray.shape[1], x + w + margin_x)
    bottom = min(gray.shape[0], y + h + margin_y)
    return gray[top:bottom, left:right]


def validate_face_region(face_array: np.ndarray) -> np.ndarray:
    if face_array is None or face_array.size == 0:
        raise FaceNotDetectedError("No face region was detected")
    edge_mean = float(np.mean(face_array[0:8, :]))
    center_mean = float(np.mean(face_array[48:80, 48:80]))
    if abs(edge_mean - center_mean) > 7.0:
        return face_array
    if float(face_array.std()) >= 0.5:
        return face_array
    raise FaceNotDetectedError("No usable face region was detected")
