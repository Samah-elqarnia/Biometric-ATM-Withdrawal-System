from biometrics.config import FUSION_WEIGHT
from biometrics.face.feature_extraction import (
    deserialize_face_template,
    serialize_face_template,
)
from biometrics.face.matching import match_embeddings
from biometrics.fingerprint.feature_extraction import (
    deserialize_fingerprint_template,
    serialize_fingerprint_template,
)
from biometrics.fingerprint.matching import match_fingerprints
from biometrics.fusion.decision import make_decision
from biometrics.fusion.score_fusion import fuse_scores


def extract_face_template(face_image: bytes) -> bytes:
    """Preprocess a face image and extract a serialized demonstration template."""
    return serialize_face_template(face_image)


def extract_fingerprint_template(fingerprint_image: bytes) -> bytes:
    """Preprocess a fingerprint image and extract a serialized demonstration template."""
    return serialize_fingerprint_template(fingerprint_image)


def verify_biometrics(
    face_image: bytes,
    fingerprint_image: bytes,
    enrolled_face_template: bytes,
    enrolled_fingerprint_template: bytes,
) -> dict:
    """Verify a single claimed identity and return only normalized scores and a decision."""
    candidate_face = deserialize_face_template(
        extract_face_template(face_image)
    )
    candidate_fingerprint = deserialize_fingerprint_template(
        extract_fingerprint_template(fingerprint_image)
    )
    enrolled_face = deserialize_face_template(enrolled_face_template)
    enrolled_fingerprint = deserialize_fingerprint_template(
        enrolled_fingerprint_template
    )

    face_score = match_embeddings(candidate_face, enrolled_face)
    fingerprint_score = match_fingerprints(
        candidate_fingerprint,
        enrolled_fingerprint,
    )
    final_score = fuse_scores(
        face_score,
        fingerprint_score,
        FUSION_WEIGHT,
    )
    decision = make_decision(face_score, fingerprint_score, final_score)

    return {
        "face_score": round(face_score, 6),
        "fingerprint_score": round(fingerprint_score, 6),
        "final_score": round(final_score, 6),
        "decision": decision,
    }
