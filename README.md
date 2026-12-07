# Projet biométrique multimodal - Étudiant 1

Prototype académique du pipeline biométrique visage + empreinte digitale pour un retrait bancaire simulé.

## Périmètre

Ce dépôt contient la part de l'étudiant 1 :

- Prétraitement des visages et empreintes.
- Extraction de gabarits de démonstration.
- Comparaison 1:1.
- Fusion pondérée des scores.
- Décision avec seuil individuel par modalité.
- FAR, FRR, EER et courbes ROC.
- Tests unitaires et démonstration locale.

Le backend, PostgreSQL, les interfaces React, le chiffrement AES-GCM et les mécanismes de sécurité sont volontairement laissés à leurs étudiants responsables.

## Installation

```bash
python3 -m venv .venv
source .venv/bin/activate
python -m pip install -r biometrics/requirements.txt
python -m pip install -e .
python -m pytest biometrics/tests -q
python biometrics/examples/demo.py
```

## Structure

```text
biometrics/
  face/
  fingerprint/
  fusion/
  evaluation/
  tests/
  examples/
docs/
  contracts.md
  rapport/01_pipeline_evaluation/
```

## API publique

```python
from biometrics.api import (
    extract_face_template,
    extract_fingerprint_template,
    verify_biometrics,
)
```

`extract_*_template` renvoie un gabarit sérialisé en JSON représenté comme `bytes`. Il s'agit d'une implémentation reproductible de démonstration, pas d'un modèle biométrique certifié.
