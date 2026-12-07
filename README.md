# Projet biométrique multimodal - Étudiant 1

Module biométrique autonome pour un système multimodal visage + empreinte.

## Installation et exécution

```bash
python3 -m venv .venv
source .venv/bin/activate
python -m pip install -r biometrics/requirements.txt
python -m pip install -e .
pytest -q biometrics/tests
python biometrics/examples/demo.py
```

## Jeux de données

```bash
python scripts/download_datasets.py
python scripts/run_experiments.py
python biometrics/examples/real_dataset_demo.py
```

- Olivetti Faces : 40 identités, 400 images.
- SOCOFing : comparaisons réelles/Altered Easy.
- Les données restent dans `data/`, exclu de Git.

## Résultats

- [Métriques JSON](/Users/samah/biometrie_project/biometrics/evaluation/results/metrics.json)
- [Courbe visage](/Users/samah/biometrie_project/biometrics/evaluation/results/face_roc.png)
- [Courbe empreinte](/Users/samah/biometrie_project/biometrics/evaluation/results/fingerprint_roc.png)
