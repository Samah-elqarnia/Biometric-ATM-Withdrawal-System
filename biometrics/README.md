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

- `face_score >= 0.645`
- `fingerprint_score >= 0.965`
- `final_score >= 0.775`

Ces seuils (et le poids w = 0.50) ont été choisis sur la moitié validation du jeu de démonstration, puis évalués sur la moitié test (séparation par identité). Détails et résultats : `evaluation/results/metrics.json`. Le seuil d'empreinte est élevé car les descripteurs de démonstration concentrent les scores dans [0.9, 1] ; il sera à recalibrer avec un extracteur de production.

## Erreurs

- `INVALID_IMAGE`
- `LOW_IMAGE_QUALITY`
- `FACE_NOT_DETECTED`
- `FINGERPRINT_UNREADABLE`
- `INVALID_TEMPLATE`
- `MODEL_ERROR`

## Évaluation

Le protocole complet s'exécute avec :

```bash
python -m biometrics.evaluation.experiments
```

Il génère un jeu synthétique documenté (40 identités simulées appariées visage + empreinte, 3 captures par identité, séparation validation/test par identité), choisit les seuils sur la validation (minimisation de |FAR − FRR|) et écrit dans `evaluation/results/` :

- `metrics.json` : FAR, FRR et EER sur le test pour le visage, l'empreinte et la fusion ;
- `roc_face.json`, `roc_fingerprint.json`, `roc_fusion.json` : courbes ROC (données JSON, sans images).

Résultats sur le jeu de test (décembre 2026, jeu synthétique) :

| Modalité | Seuil | FAR | FRR | EER |
|---|---|---|---|---|
| Visage | 0.645 | 0.0100 | 0.0000 | 0.0050 |
| Empreinte | 0.965 | 0.0000 | 0.0000 | 0.0000 |
| Fusion | 0.775 | 0.0267 | 0.0000 | 0.0133 |

Ces chiffres valident le protocole sur un jeu synthétique ; ils ne constituent pas une performance de production. La vivacité (photo, vidéo, faux doigt) n'est pas évaluée.

## Démonstration

```bash
python -m biometrics.examples.demo
```
