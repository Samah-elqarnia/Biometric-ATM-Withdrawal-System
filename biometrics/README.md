# Package biométrique

## Fonctions publiques

```python
extract_face_template(face_image: bytes) -> bytes
extract_fingerprint_template(fingerprint_image: bytes) -> bytes
verify_biometrics(
    face_image,
    fingerprint_image,
    enrolled_face_template,
    enrolled_fingerprint_template,
) -> dict
```

## Format des gabarits

Les gabarits sont des objets JSON sérialisés en UTF-8 :

- `type`
- `model_version`
- `embedding`

Ils ne contiennent pas l'image source. Ce format est une représentation de démonstration.

## Modèle utilisé

La version actuelle utilise des vecteurs déterministes dérivés des pixels :

- Visage : matrice normalisée de 32 × 32 pixels.
- Empreinte : statistiques locales normalisées sur 256 blocs de 8 × 8.

Cette approche permet un prototype reproductible sans téléchargement de modèle. Elle ne constitue pas une reconnaissance biométrique de production. Pour un déploiement réel, le module peut être remplacé par ArcFace, FaceNet ou un extracteur certifié sans modifier les contrats publics.

## Scores

Tous les scores sont compris entre 0 et 1 :

```text
score final = 0.50 × score visage + 0.50 × score empreinte
```

La décision exige simultanément :

- `face_score >= 0.75`
- `fingerprint_score >= 0.75`
- `final_score >= 0.75`

Ces valeurs sont initiales. Elles doivent être recalibrées sur un jeu de validation séparé, puis évaluées sur un jeu de test indépendant.

## Erreurs

- `INVALID_IMAGE`
- `LOW_IMAGE_QUALITY`
- `FACE_NOT_DETECTED`
- `FINGERPRINT_UNREADABLE`
- `INVALID_TEMPLATE`
- `MODEL_ERROR`

## Évaluation

Le package fournit les fonctions pour calculer FAR, FRR, EER et les courbes ROC. Aucun pourcentage n'est considéré comme acquis avant exécution sur un jeu documenté.

## Démonstration

```bash
python biometrics/examples/demo.py
python scripts/download_datasets.py
python scripts/run_experiments.py
python biometrics/examples/real_dataset_demo.py
```
