# Jeux de données et modèles

## Jeu visage

- Source : Olivetti Faces
- Source officielle : https://scikit-learn.org/stable/datasets/real_world.html#the-olivetti-faces-dataset
- Hébergement : Figshare
- Licence / usage : licence non vérifiée (jeu historique de visages AT&T ; les conditions d'usage restent à confirmer avant toute publication).
- Archive : `data/raw/olivetti.mat`
- Téléchargement : `python scripts/download_datasets.py`

Le jeu est utilisé sans associer artificiellement les identités visage à des identités empreinte.

## Jeu empreintes

- Source : SOCOFing
- Dépôt : https://github.com/angeliquebouchard/SOCOfing
- Licence / usage : licence non vérifiée (aucun fichier de licence relevé dans le dépôt cité ; à confirmer avant toute publication).
- Archive : `data/raw/socofing.zip`
- Téléchargement : `python scripts/download_datasets.py`
- Comparaisons positives : empreinte réelle comparée à une variante Altered Easy du même sujet et même doigt.
- Comparaisons négatives : images provenant de sujets différents.

## Modèles

La version actuelle ne télécharge pas de modèle neuronal. Elle fournit une mise en oeuvre déterministe pour tests académiques :

- Visage (`face-lbphog-v1`) : détection optionnelle (cascade Haar fournie dans la roue OpenCV, aucun téléchargement), puis histogrammes LBP uniformes (3776 valeurs) et HOG (1764 valeurs) sur une grille 8 × 8, choisis sur la validation parmi LBP / HOG / LBP+HOG (non réversible). Aucun modèle ArcFace/FaceNet : les modèles préentraînés courants (insightface, etc.) ont des licences non commerciales, leur somme de contrôle ne peut pas être vérifiée ici et les données de démonstration sont des textures, pas des visages.
- Empreinte (`fingerprint-gabor-v1`) : filtre médian 3×3, puis amélioration des crêtes par un banc de filtres de Gabor orientés selon le champ d'orientation local ; un contrôle qualité fondé sur les crêtes (énergie de bande et cohérence d'orientation) refuse le bruit aléatoire et les dégradés lisses ; descripteur de 1024 valeurs par blocs 8×8 (orientation pondérée par la cohérence, moyenne et écart-type de l'image filtrée). Voir `biometrics/README.md`.

Cette implémentation est reproductible mais ne constitue pas un modèle biométrique de production. Une implémentation ArcFace/FaceNet ou un modèle d'empreinte certifié peut remplacer les extracteurs tout en conservant les fonctions publiques de `biometrics.api`.

## Exécution

Évaluation versionnée, sur données synthétiques (le protocole décrit dans `biometrics/README.md`) :

```bash
python -m biometrics.evaluation.experiments
pytest -q biometrics/tests
python -m biometrics.examples.demo
```

Les métriques de ce protocole sont écrites dans `biometrics/evaluation/results/metrics.json`, avec les courbes ROC (`roc_*.json` et `roc_*.svg`) dans le même dossier.

Évaluation sur les jeux publics téléchargés (Olivetti et SOCOFing, téléchargés dans `data/`, hors dépôt) :

```bash
python scripts/download_datasets.py
python scripts/run_experiments.py
```

Ce second script écrit dans `biometrics/evaluation/results_experiments/` (dossier non versionné) et n'écrase jamais `results/metrics.json`. Il garde un seuil fixe de 0,75 et ne sépare pas validation et test : ses chiffres ne doivent pas être cités (bloc
`legacy_single_modality_olivetti_socofing`).

Résultats réels par modalité, avec le protocole actuel (seuil choisi sur la validation, mesuré sur un test disjoint) :

```bash
python scripts/evaluate_real_datasets.py
```

Visage sur Olivetti (40 sujets, 3 captures, 20 validation / 20 test) et empreinte sur SOCOFing (100 doigts validation / 100 test, capture réelle contre variante Altered-Easy du même doigt). Écriture dans `data/real-evaluation/` (dossier non versionné). La fusion **n'est pas mesurée** : aucune base publique ne fournit visage et empreinte de la même personne. Le fichier ne donne que les bornes de la décision ET (`FAR_fusion <= min(FAR_visage, FAR_empreinte)`, `FRR_fusion >= max(...)`), et ne touche pas `results/metrics.json`.
