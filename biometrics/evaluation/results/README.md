# Résultats d'évaluation (`results/`)

## Fichiers valides

- `metrics.json` : résultats versionnés (`status: synthetic_demonstration`),
  contrôlés par `biometrics/tests/test_evaluation.py`. Évaluation sur textures
  synthétiques : aucune conclusion sur des humains.
  Les anciens blocs Olivetti/SOCOFing (seuil 0,75) sont isolés sous la clé
  `legacy_single_modality_olivetti_socofing` : obsolètes, ne pas les citer ; `GET /metrics` ne
  les renvoie pas.
- `roc_face.json`, `roc_fingerprint.json`, `roc_fusion.json` et les `.svg`
  associés : courbes ROC du protocole actuel.

## Fichiers obsolètes (conservés, non supprimés)

| Fichier | Statut |
|---|---|
| `rapport_resultats.md` | OBSOLÈTE : ancien protocole (seuil 0,75, pas de séparation validation/test), renvoie vers des PNG absents. Bandeau ajouté en tête. |
| `face_roc.json` | OBSOLÈTE : ROC de l'ancien protocole Olivetti produite par l'ancien `run_experiments.py`. Ne pas citer ; utiliser `roc_face.json`. |
| `fingerprint_roc.json` | OBSOLÈTE : ROC de l'ancien protocole SOCOFing. Ne pas citer ; utiliser `roc_fingerprint.json`. |

Les fichiers JSON ne sont pas modifiés (pas de champ de statut ajouté) : leur
statut obsolète est documenté ici uniquement.

## Régénération

`scripts/run_experiments.py` écrit désormais dans
`biometrics/evaluation/results_experiments/` (option `--output-dir`) et
n'écrase plus ce dossier.
