# Package biométrique — démonstrateur, données synthétiques uniquement

Le package fournit au backend un **contrat stable**, pas une authentification
biométrique validée sur des personnes. Le code actuel crée des empreintes
numériques de textures ; une image texturée sans visage peut être acceptée.
Ne pas enrôler de sujet réel avant d'avoir intégré un détecteur/aligneur de
visage, un véritable modèle d'embedding, un extracteur d'empreinte éprouvé,
une évaluation sur captures appariées et les protections de l'étudiant 3.

## API publique (appelée exclusivement par le backend)

```python
extract_face_template(face_image: bytes) -> bytes
extract_fingerprint_template(fingerprint_image: bytes) -> bytes
verify_biometrics(
    face_image: bytes, fingerprint_image: bytes,
    enrolled_face_template: bytes, enrolled_fingerprint_template: bytes,
) -> dict  # face_score, fingerprint_score, final_score, decision
```

Entrée : octets PNG/JPEG/BMP, au plus 10 Mio, dimensions entre 32 et 4096
pixels/axe (256–2048 recommandé). Images très floues, très sombres ou
surexposées et images vides sont rejetées. Les exceptions `BiometricError`
portent un code (`INVALID_IMAGE`, `LOW_IMAGE_QUALITY`, `FACE_NOT_DETECTED`,
`FINGERPRINT_UNREADABLE`, `INVALID_TEMPLATE`, `MODEL_ERROR`).
**Le backend doit retenir les scores côté serveur** ; il ne renvoie que la
décision, jamais les gabarits.

Les gabarits sont des octets JSON UTF-8 avec `type`, `model_version`
(`face-demo-v1` ou `fingerprint-gabor-v1`) et `embedding` (1024 nombres finis).
Ils ne contiennent aucune image, mais restent des données biométriques
potentiellement sensibles : le backend doit les chiffrer avant stockage.
Une version incompatible ou un vecteur malformé est rejeté.

## Modèle et décision

- Visage **démo** : image normalisée 128 × 128, contrôle grossier de région
  (PAS de détection/alignement facial réel), vecteur pixel 32 × 32.
- Empreinte **démo** (`fingerprint-gabor-v1`) : normalisation en niveaux de
  gris, filtre médian 3 × 3, amélioration des crêtes par banc de Gabor orienté
  par le champ d'orientation, puis 256 blocs de 8 × 8 avec quatre descripteurs
  (cos 2θ et sin 2θ pondérés par la cohérence, moyenne et écart-type de l'image
  améliorée). Pas d'extraction de minuties.
  Contrôle qualité fondé sur les crêtes (`fingerprint/quality.py`) : l'image est
  refusée (`FINGERPRINT_UNREADABLE`) si l'énergie dans la bande des crêtes est
  < 0.10 de l'énergie totale ou si la cohérence d'orientation est < 0.50. Bruit
  aléatoire (blanc, gaussien ou lissé) et dégradés lisses sont ainsi refusés.
  **Les gabarits empreinte enrôlés avec `fingerprint-demo-v1` sont invalides :
  ré-enrôlement obligatoire** (le changement de version les fait rejeter avec
  `INVALID_TEMPLATE`).
  Limite : le contrôle ne reconnaît pas une « vraie » empreinte ; tout motif
  périodique orienté (rayures, tissu) est accepté.
  Mesuré : un bruit très lissé (sigma 10) est accepté dans 12 % des cas, des
  dégradés fortement écrêtés (marches saturées) dans 23 %, et la marge de cohérence
  disparaît avec un bruit additionnel très fort (sigma 80).
- Scores cosinus ramenés dans [0, 1] ; `final = w × face + (1-w) × fingerprint`.
  `w=0.5` choisi parmi 0.1..0.9 sur la validation synthétique.
- Décision : `face ≥ 0.7879` **et** `fingerprint ≥ 0.9072` **et**
  `final ≥ 0.8284`. Ces **seuils démo** viennent d'un jeu synthétique ;
  ils ne prouvent aucun niveau de sûreté sur des personnes.

## Évaluation reproductible

```bash
python -m pytest -q biometrics/tests
python -m biometrics.examples.demo
python -m biometrics.evaluation.experiments
```

Le dernier appel génère **uniquement** des textures synthétiques appariées
(40 identités fictives ; empreintes = champs de crêtes sinusoïdaux orientés, visages = textures lisses, 20 validation et 20 test, 3 captures/identité,
40 essais positifs et 300 négatifs par split). Il choisit w et les trois
seuils sur la validation puis produit `evaluation/results/metrics.json` et
les ROC au format JSON **et SVG** sans images sources.
FAR/FRR mesurent la décision réelle à trois seuils ; EER est calculé au
croisement FAR=FRR de la ROC du jeu test, pas au seuil d'exploitation. La
ROC fusion garde les seuils des deux modalités fixes.

Sur ce seul jeu synthétique, l'exécution versionnée donne 0/300 essais
imposteurs acceptés et 0/40 essais authentiques refusés au seuil choisi
(FAR=FRR=EER=0 pour chaque modalité et la décision complète). **Cela ne
permet aucune conclusion sur les faux acceptés/rejetés chez des humains.**

Pour évaluer des images réelles *uniquement si elles sont consenties,
appariées et gardées hors Git* :

```bash
pip install -e .                       # une fois, depuis la racine du dépôt
python -m biometrics.examples.demo     # démo (sans installation : PYTHONPATH=$PWD)
python scripts/download_datasets.py
python scripts/run_experiments.py
python biometrics/examples/real_dataset_demo.py
```

`real_dataset_demo.py` associe un visage Olivetti à une empreinte SOCOFing (deux personnes
différentes) : association **artificielle**, démonstration technique de l'API, hors évaluation. Il
affiche un avertissement à l'exécution ; ne jamais s'en servir pour mesurer FAR, FRR ou EER.

`python biometrics/examples/demo.py` échoue avec `ModuleNotFoundError: biometrics`
si le paquet n'est pas installé : utiliser `pip install -e .` ou la forme
`python -m biometrics.examples.demo` lancée depuis la racine.

`scripts/run_experiments.py` écrit par défaut dans
`biometrics/evaluation/results_experiments/` (option `--output-dir`), jamais dans
`biometrics/evaluation/results/`. Le fichier versionné
`results/metrics.json` (format `synthetic_demonstration`, contrôlé par
`biometrics/tests/test_evaluation.py`) n'est donc plus écrasé. Le dossier
`results_experiments/` est régénérable et ne doit pas être considéré comme un
résultat de référence.

Dépendances d'évaluation facultatives (`matplotlib` pour les courbes ROC,
`scipy` pour lire Olivetti) : `pip install -e ".[evaluation]"`. Elles ne sont
pas nécessaires à l'exécution de l'API biométrique.

Une ligne du CSV par comparaison positive avec colonnes
`identity_id,split,face_enrollment,fingerprint_enrollment,face_probe,fingerprint_probe`.
Chaque identité apparaît dans **un seul** split (`validation`/`test`) et
fournit les deux modalités de **la même personne**. Les chemins relatifs
restent sous le dossier du CSV. `provenance.json` doit fournir
`{"origin":"...","license":"...","consent":true}` : `true` atteste que
le consentement est documenté hors dépôt (le logiciel ne peut pas vérifier
la preuve lui-même). Aucun nom ou détail personnel dans les métadonnées.
Deux identités au moins par split. L'outil lit les images en
mémoire et écrit uniquement des **résultats agrégés** dans `data/` (ignoré
par Git). Aucun jeu humain, licence ni preuve de consentement n'est fourni
dans le dépôt : ne pas présenter la démo synthétique comme leur substitut.

Limitations supplémentaires : pas de preuve de vivacité (photo/vidéo/faux
doigt), pas d'étude des biais et pas de métrique de performance humaine.
