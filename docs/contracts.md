# Contrats techniques

## Images

- Entrée : `bytes` contenant une image décodée par Pillow.
- Formats acceptés : JPEG, PNG ou BMP.
- Taille maximale proposée : 10 Mo.
- Dimensions recommandées : 256 à 2048 pixels.
- Une image trop petite, illisible ou noire est rejetée.

## Gabarits

- `extract_face_template` retourne un JSON sérialisé en UTF-8.
- `extract_fingerprint_template` retourne un JSON sérialisé en UTF-8.
- Les gabarits ne contiennent aucune image source.
- Les champs incluent une version de modèle et un vecteur numérique.

## Scores

Tous les scores sont normalisés dans `[0, 1]` :

- `face_score`
- `fingerprint_score`
- `final_score`

## Décision

Une vérification est acceptée uniquement si :

```text
face_score >= Tv
fingerprint_score >= Te
final_score >= Tf
```

## Erreurs normalisées

- `FACE_NOT_DETECTED`
- `FINGERPRINT_UNREADABLE`
- `LOW_IMAGE_QUALITY`
- `INVALID_IMAGE`
- `INVALID_TEMPLATE`
- `MODEL_ERROR`

## Répartition

Le backend doit appeler uniquement les fonctions publiques de `biometrics.api`.
