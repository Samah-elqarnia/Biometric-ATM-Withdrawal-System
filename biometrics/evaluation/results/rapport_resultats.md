> **OBSOLÈTE : ne pas citer ce rapport.** Il décrit un ancien protocole
> (Olivetti/SOCOFing, seuil 0,75, sans séparation validation/test) et renvoie
> vers des PNG absents (`face_roc.png`, `fingerprint_roc.png`). Il contredit le
> protocole actuel. Références valides : `metrics.json` (même dossier),
> `roc_*.json` / `roc_*.svg` et `docs/rapport/01_pipeline_evaluation/README.md`.
> Voir aussi `README.md` de ce dossier. Contenu conservé ci-dessous à titre
> d'historique.

# Rapport des résultats expérimentaux

**Projet :** authentification biométrique multimodale (prototype académique)  
**Date d'exécution :** 7 décembre 2026  
**Scripts :** `scripts/run_experiments.py`  
**Résultats détaillés :** [`metrics.json`](./metrics.json)  
**Courbes ROC :** [`face_roc.png`](./face_roc.png), [`fingerprint_roc.png`](./fingerprint_roc.png)

## 1. Jeux de données

| Modalité | Jeu de données | Comparaisons positives | Comparaisons négatives |
|---|---|---:|---:|
| Visage | Olivetti Faces | 200 | 250 |
| Empreinte | SOCOFing | 250 | 250 |

- **Olivetti Faces** : 400 images en niveaux de gris de 40 personnes. Les comparaisons positives utilisent deux images de la même identité; les négatives utilisent des identités différentes.
- **SOCOFing** : les positives associent une empreinte de la section `Real` à une variante `Altered-Easy` du même sujet/doigt. Les négatives sont tirées entre sujets différents.
- Les données visage et empreinte viennent de jeux distincts. Aucune correspondance d'identité entre les deux jeux n'est connue ou supposée.

## 2. Protocole et paramètres

- Comparaison de vérification **1:1**.
- Prétraitement local et extraction déterministe de caractéristiques par le prototype; aucun modèle neuronal externe n'a été téléchargé ou utilisé.
- Score d'acceptation fixé à **0,75** pour chaque modalité.
- Métriques FAR/FRR au seuil 0,75.
- EER estimé à partir d'une recherche de seuil sur une grille de 0 à 1 par pas de 0,001.
- Courbe ROC échantillonnée sur 101 seuils.
- Les essais ont été générés avec une graine pseudo-aléatoire fixée dans le script.

## 3. Résultats

| Modalité | Seuil opérationnel | FAR | FRR | EER estimé | Seuil EER estimé |
|---|---:|---:|---:|---:|---:|
| Visage | 0,750 | 36,0 % | 10,0 % | 22,0 % | 0,789 |
| Empreinte | 0,750 | 99,6 % | 0,0 % | 0,4 % | 0,977 |

### Interprétation

- **Visage :** au seuil testé, environ 36 % des comparaisons de personnes différentes sont faussement acceptées, tandis que 10 % des comparaisons positives sont rejetées. Le seuil 0,75 n'est donc pas adapté à une décision sensible.
- **Empreinte :** le FAR de 99,6 % au seuil 0,75 rend ce réglage inutilisable. L'EER estimé à 0,4 % apparaît autour du seuil 0,977, ce qui illustre combien la décision dépend du seuil. Cette estimation n'est pas une garantie de performance hors de cet échantillon.
- **Fusion visage + empreinte :** aucun résultat de fusion n'est rapporté. Les identités ne sont pas appariées entre Olivetti Faces et SOCOFing; combiner leurs scores créerait des essais artificiels et invaliderait l'évaluation multimodale.

## 4. Limites

1. Ces résultats sont exploratoires et ne démontrent pas une performance biométrique exploitable.
2. Les extracteurs actuels sont des caractéristiques simples dérivées des pixels, pas ArcFace, FaceNet ni un extracteur d'empreintes certifié.
3. Le protocole ne constitue pas un test final indépendant : il n'y a pas de séparation validation/test au niveau des identités. Le seuil EER est estimé sur les scores de l'expérience elle-même.
4. Les essais négatifs sont échantillonnés; les métriques dépendent donc des paires et du jeu utilisés.
5. SOCOFing `Altered-Easy` mesure une comparaison avec des versions altérées synthétiquement; ce n'est pas équivalent à des acquisitions répétées au moyen d'un capteur bancaire réel.
6. La vivacité, les attaques de présentation, la représentativité de la population marocaine et les biais n'ont pas été évalués.

**Conclusion :** le prototype démontre l'exécution du pipeline et le calcul des métriques. Les valeurs obtenues ne doivent pas être présentées comme des résultats de production. Il faut remplacer les extracteurs de démonstration, utiliser des jeux autorisés avec des identités appariées pour les deux modalités, puis fixer les seuils sur validation et rapporter les performances sur un test indépendant.

## 5. Reproduction

Depuis la racine du projet :

```bash
python scripts/download_datasets.py
python scripts/run_experiments.py
python -m pytest biometrics/tests -q
```

Le script écrit les valeurs numériques et les points ROC dans ce dossier. Les archives téléchargées sont conservées sous `data/` et ne doivent pas être ajoutées au dépôt Git.

## 6. Sources

- [Olivetti Faces — documentation scikit-learn](https://scikit-learn.org/stable/datasets/real_world.html#the-olivetti-faces-dataset)
- [SOCOFing — dépôt source utilisé](https://github.com/angeliquebouchard/SOCOfing)
