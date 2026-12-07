# Pipeline biométrique et évaluation

## Objectif

Décrire l'implémentation du visage, de l'empreinte et de leur fusion dans le prototype académique.

## Contenu à compléter avec les résultats réels

- Sources, licences et consentements des données.
- Nombre d'identités et de comparaisons positives/négatives.
- Séparation identité/jeu de validation/jeu de test.
- Paramètres du modèle et des prétraitements.
- Poids de fusion choisi.
- Seuil visage, seuil empreinte et seuil final.
- FAR, FRR, EER et courbe ROC.
- Tests de flou, bruit, mauvais éclairage et qualité faible.
- Limitations sur la vivacité et les biais.

## Commandes

```bash
pytest -q biometrics/tests
python biometrics/examples/demo.py
python scripts/download_datasets.py
python scripts/run_experiments.py
python biometrics/examples/real_dataset_demo.py
```
