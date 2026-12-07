import numpy as np

from biometrics.errors import FaceNotDetectedError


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
