# Jeux de données et modèles

## Jeu visage

- Source : Olivetti Faces
- Source officielle : https://scikit-learn.org/stable/datasets/real_world.html#the-olivetti-faces-dataset
- Hébergement : Figshare
- Licence / usage : jeu historique de visages AT&T, vérifier les conditions d'usage avant publication.
- Archive : `data/raw/olivetti.mat`
- Téléchargement : `python scripts/download_datasets.py`

Le jeu est utilisé sans associer artificiellement les identités visage à des identités empreinte.

## Jeu empreintes

- Source : SOCOFing
- Dépôt : https://github.com/angeliquebouchard/SOCOfing
- Archive : `data/raw/socofing.zip`
- Téléchargement : `python scripts/download_datasets.py`
- Comparaisons positives : empreinte réelle comparée à une variante Altered Easy du même sujet et même doigt.
- Comparaisons négatives : images provenant de sujets différents.

## Modèles

La version actuelle ne télécharge pas de modèle neuronal. Elle fournit une mise en oeuvre déterministe pour tests académiques :

- Visage (`face-lbphog-v1`) : détection optionnelle (cascade Haar fournie dans la roue OpenCV, aucun téléchargement), puis histogrammes LBP uniformes (3776 valeurs) et HOG (1764 valeurs) sur une grille 8 × 8, choisis sur la validation parmi LBP / HOG / LBP+HOG (non réversible). Aucun modèle ArcFace/FaceNet : les modèles préentraînés courants (insightface, etc.) ont des licences non commerciales, leur somme de contrôle ne peut pas être vérifiée ici et les données de démonstration sont des textures, pas des visages.
- Empreinte : statistiques normalisées de blocs 8×8.

Cette implémentation est reproductible mais ne constitue pas un modèle biométrique de production. Une implémentation ArcFace/FaceNet ou un modèle d'empreinte certifié peut remplacer les extracteurs tout en conservant les fonctions publiques de `biometrics.api`.

## Exécution

```bash
python scripts/download_datasets.py
python scripts/run_experiments.py
pytest -q biometrics/tests
python biometrics/examples/demo.py
```

Les métriques sont écrites dans `biometrics/evaluation/results/metrics.json`. Les courbes sont enregistrées dans le même dossier.
