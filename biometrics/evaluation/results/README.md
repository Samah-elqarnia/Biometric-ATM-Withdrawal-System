# Résultats d'évaluation (`results/`)

## Fichiers valides

- `metrics.json` : résultats versionnés (`status: synthetic_demonstration`),
  contrôlés par `biometrics/tests/test_evaluation.py`. Évaluation sur textures
  synthétiques : aucune conclusion sur des humains.
  Les anciens blocs Olivetti/SOCOFing (seuil 0,75) sont isolés sous la clé
  `legacy_single_modality_olivetti_socofing` : obsolètes, ne pas les citer ; `GET /metrics` ne
  les renvoie pas.
- Clé additive `degraded_conditions` de `metrics.json` (L3) : robustesse aux dégradations
  des seules captures probe (voir `biometrics/README.md`), seuils courants non recalibrés,
  graine 2027, données synthétiques. Non servie par `GET /metrics`. Régénération :
  `python -m biometrics.evaluation.experiments --output-dir <dossier_temporaire>` puis
  report de `metrics.json` en conservant la clé legacy (non régénérée) ; `--skip-degraded`
  omet le scénario. Résultats mesurés (40 probes authentiques, 300 imposteurs) : au seuil
  visage 0,9781, le FRR visage est de 100 % dès un bruit additionnel sigma 10, un flou de
  rayon 1 ou une occlusion de 10 % (FAR 0 % ; l'EER visage varie de 3 % à 52 % selon la dégradation, donc l'ordre
  des scores est en partie conservé mais plus aucun authentique ne passe le seuil fixe). Flou
  de rayon 3 et 4 : 30,6 % et 47,4 % des probes refusées par le contrôle qualité. Empreinte :
  FRR 0 % jusqu'à sigma 50 et contraste x0,25, 2,5 % à sigma 80 ; contraste x0,1 et x0,05 :
  100 % de refus qualité (aucun score). Fusion : visage dégradé seul, FRR 100 % dans tous
  les cas ; empreinte dégradée seule, FRR 0 % sauf sigma 80 (2,5 %) et refus qualité total
  pour contraste x0,1/x0,05. Sur ces textures synthétiques, aucune conclusion sur des humains.
- `metrics_real.json` : résultats **réels** par modalité (Olivetti pour le visage,
  SOCOFing pour l'empreinte), écrits par
  `python scripts/evaluate_real_datasets.py --publish`. Schéma différent : `face` et
  `fingerprint` seulement, pas de `test_results`, et `fusion.measured = false` avec les
  bornes de la décision ET (aucune base publique n'apparie visage et empreinte d'une même
  personne). Servi par `GET /metrics/real`, jamais par `GET /metrics`. Contrôlé par
  `backend/app/tests/test_metrics_endpoint.py`.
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
