# Pipeline biométrique et évaluation

## Objectif

Décrire l'implémentation du visage, de l'empreinte et de leur fusion dans le prototype académique, et présenter les résultats du protocole d'évaluation.

## Implémentation

- **Visage** : décodage et contrôle du format, normalisation (128 × 128, niveaux de gris), contrôle de la région du visage, embedding de 1024 dimensions (échantillonnage 32 × 32), comparaison par similarité cosinus ramenée dans [0, 1].
- **Empreinte** : niveaux de gris, contraste, réduction du bruit, amélioration des crêtes (prétraitement normalisé), contrôle de qualité (rejet si inexploitable), vecteur de 1024 dimensions (statistiques locales sur 256 blocs de 8 × 8), comparaison cosinus.
- **Fusion** : `S_final = 0.50 × S_visage + 0.50 × S_empreinte`, décision à trois seuils (`S_visage ≥ Tv` **et** `S_empreinte ≥ Te` **et** `S_final ≥ Tf`).
- **Modèle** : `demo-v1`, descripteurs déterministes dérivés des pixels (prototype reproductible sans téléchargement de modèle). Remplaçable par ArcFace ou FaceNet sans changer les contrats publics.

## Jeu de données

Aucune donnée biométrique réelle n'est utilisée. Le protocole s'exécute sur un **jeu synthétique documenté** :

- 40 identités simulées, chacune produisant ses **deux modalités appariées** (visage + empreinte) : aucune association artificielle entre bases sans correspondance ;
- structure de base propre à chaque identité (grattage sinusoïdal + blobs gaussiens) avec un bruit propre par capture ;
- 3 captures par identité (1 enrôlement + 2 probes), 2 essais positifs par identité ;
- 300 essais négatifs tirés par split (graine fixe 2026, protocole reproductible) ;
- **séparation validation / test par identité** : 20 identités de validation, 20 de test, sans chevauchement.

## Choix des seuils

w, Tv, Te et Tf sont choisis sur la validation (minimisation de |FAR − FRR| sur la grille [0, 1]), puis évalués sur le test :

| Paramètre | Valeur retenue | Valeur initiale |
|---|---|---|
| w (poids de fusion) | 0.50 | 0.50 |
| Tv (visage) | 0.645 | 0.75 |
| Te (empreinte) | 0.965 | 0.75 |
| Tf (fusion) | 0.775 | 0.75 |

## Résultats (jeu de test, décembre 2026)

| Modalité | Seuil | FAR | FRR | EER |
|---|---|---|---|---|
| Visage seul | 0.645 | 0.0100 | 0.0000 | 0.0050 |
| Empreinte seule | 0.965 | 0.0000 | 0.0000 | 0.0000 |
| Fusion | 0.775 | 0.0267 | 0.0000 | 0.0133 |

Les courbes ROC (données JSON, sans images) sont versionnées dans `biometrics/evaluation/results/` : `roc_face.json`, `roc_fingerprint.json`, `roc_fusion.json`. Le détail complet figure dans `biometrics/evaluation/results/metrics.json`.

## Tests

Scénarios couverts par `biometrics/tests/` (14 tests) : image inexploitable, image vide/monotone (qualité insuffisante), taille d'embedding, score élevé pour une même capture, normalisation, fusion pondérée, acceptation à trois seuils, refus d'une modalité faible malgré une fusion suffisante (avec les seuils initiaux et avec les seuils calibrés).

## Limites

- Les résultats proviennent d'un **jeu synthétique** : ils valident le protocole et la chaîne complète, pas la performance d'un modèle de production.
- Le seuil d'empreinte (0.965) est élevé : les descripteurs de démonstration concentrent les scores dans [0.9, 1]. Il sera à recalibrer avec un extracteur certifié.
- **Pas d'évaluation de vivacité** (photo, vidéo, faux doigt) ni d'analyse des biais.
- EER calculé comme (FAR + FRR) / 2 au seuil retenu (cf. `evaluation/metrics.py`).
- Un vrai déploiement exigera un jeu apparié, consenti et documenté (origine, licence, nombre d'essais).

## Commandes

```bash
python -m pytest -q biometrics/tests
python -m biometrics.examples.demo
python -m biometrics.evaluation.experiments   # régénère metrics.json et les courbes ROC
```
