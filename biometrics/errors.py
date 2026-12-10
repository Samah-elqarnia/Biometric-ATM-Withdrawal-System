class BiometricError(Exception):
    code = "MODEL_ERROR"


class InvalidImageError(BiometricError):
    code = "INVALID_IMAGE"


class LowImageQualityError(BiometricError):
    code = "LOW_IMAGE_QUALITY"


class FaceNotDetectedError(BiometricError):
    code = "FACE_NOT_DETECTED"


class MultipleFacesError(BiometricError):
    code = "MULTIPLE_FACES"


class FingerprintUnreadableError(BiometricError):
    code = "FINGERPRINT_UNREADABLE"


class InvalidTemplateError(BiometricError):
    code = "INVALID_TEMPLATE"
