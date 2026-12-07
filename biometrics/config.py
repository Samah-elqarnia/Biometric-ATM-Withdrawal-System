# Seuils calibrés sur la moitié validation du jeu synthétique de démonstration
# (protocole : python -m biometrics.evaluation.experiments, décembre 2026).
# Valeurs initiales : 0.75 / 0.75 / 0.75. Détails : evaluation/results/metrics.json.
FACE_THRESHOLD = 0.645
FINGERPRINT_THRESHOLD = 0.965
FUSION_THRESHOLD = 0.775
FUSION_WEIGHT = 0.50

MODEL_VERSION = "demo-v1"
FACE_TEMPLATE_VERSION = "face-demo-v1"
FINGERPRINT_TEMPLATE_VERSION = "fingerprint-demo-v1"

MAX_IMAGE_BYTES = 10 * 1024 * 1024
