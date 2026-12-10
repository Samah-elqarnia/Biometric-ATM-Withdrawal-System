# Seuils pour démonstration SYNTHÉTIQUE uniquement, sélectionnés sur la
# validation avec la même règle AND que l'API (voir evaluation/results/metrics.json).
# Ne pas utiliser ces valeurs sur des personnes réelles.
FACE_THRESHOLD = 0.7879
FINGERPRINT_THRESHOLD = 0.9072
FUSION_THRESHOLD = 0.8284
FUSION_WEIGHT = 0.50

MODEL_VERSION = "demo-v1"
FACE_TEMPLATE_VERSION = "face-demo-v1"
FINGERPRINT_TEMPLATE_VERSION = "fingerprint-gabor-v1"

MAX_IMAGE_BYTES = 10 * 1024 * 1024
