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
`MULTIPLE_FACES`, `FINGERPRINT_UNREADABLE`, `INVALID_TEMPLATE`, `MODEL_ERROR`).
**Le backend doit retenir les scores côté serveur** ; il ne renvoie que la
décision, jamais les gabarits.

Les gabarits sont des octets JSON UTF-8 avec `type`, `model_version`
(`face-lbphog-v1` ou `fingerprint-gabor-v1`) et `embedding` (5540 nombres finis pour le visage,
1024 pour l'empreinte).
Ils ne contiennent aucune image, mais restent des données biométriques
potentiellement sensibles : le backend doit les chiffrer avant stockage.
Une version incompatible ou un vecteur malformé est rejeté.

## Modèle et décision

- Visage **démo** (`face-lbphog-v1`) : image normalisée 128 × 128, puis concaténation de
  deux descripteurs de statistiques locales sur une grille 8 × 8 de cellules de 16 × 16 pixels,
  chacun normalisé L2 et pondéré par 1/racine(2) : LBP uniforme (8 voisins, rayon 1, 59 classes,
  histogramme de cellule normalisé L1 puis racine carrée) = 3776 valeurs, et HOG (9 orientations
  non signées, blocs 2 × 2 cellules normalisés L2) = 1764 valeurs ; total 5540 valeurs arrondies à
  6 décimales, en numpy seul. Ce n'est **pas** un modèle de reconnaissance. Il remplace le vecteur
  pixel 32 × 32 (`face-demo-v1`), qui était l'image sous-échantillonnée donc reconstructible
  (S-050) : la position des pixels dans une cellule et leurs niveaux de gris sont perdus (test :
  `biometrics/tests/test_face_descriptor.py`, la reconstruction par reshape/agrandissement ne
  corrèle pas mieux avec l'image source qu'avec une image sans rapport, borne = moyenne nulle + 3
  erreurs standard, inchangée entre candidats ; le même contrôle détecte bien l'ancienne
  miniature). Une version incompatible est rejetée : **les gabarits `face-demo-v1` et
  `face-lbp-v1` sont invalides, ré-enrôlement obligatoire** (`INVALID_TEMPLATE`).
  Choix du descripteur, auditable : critère fixé AVANT l'exécution = séparation de validation
  `min(authentiques) - max(imposteurs)` (40 authentiques, 300 imposteurs de la partie validation
  uniquement ; la partie test n'a pas servi). Résultats : LBP 0.9629 / 0.9626 -> **0.0003**
  (d' = 2.64) ; HOG 0.9951 / 0.9928 -> **0.0023** (d' = 2.28) ; LBP+HOG 0.9793 / 0.9769 ->
  **0.0024** (d' = 2.42). LBP+HOG retenu par le critère ; l'écart avec HOG (0.0023) est minime,
  et le d' aurait désigné LBP : le choix dépend du critère, fixé à l'avance. Toutes les séparations
  sont mesurées sur une échelle de score compressée près de 1 (descripteurs positifs).
  ArcFace/FaceNet (ONNX) **non retenus** : les modèles préentraînés courants (insightface...) ont
  des licences non commerciales, aucune somme de contrôle ne peut être vérifiée ici, et les données
  de démonstration sont des textures. Mesuré sur le jeu synthétique (essais de test, seuil
  choisi sur la validation) : authentiques 0.9791-0.9827 (moyenne 0.9805), imposteurs 0.8927-0.9768
  (moyenne 0.9527), marge 0.0023, FAR 0, FRR 0 ; marge faible, cinq décimales de seuil utiles.
  Deux images de bruit blanc de graines différentes ne se distinguent pas (même statistique de
  texture).
- Détection de visage (R-057, **opt-in**) : variable `FACE_DETECTION` = `off` (défaut) ou
  `required`. `required` utilise la cascade Haar `haarcascade_frontalface_default` fournie dans
  la roue `opencv-python-headless` (Apache-2.0, aucun téléchargement, version exacte épinglée
  dans `requirements.txt`) : 0 visage -> `FACE_NOT_DETECTED`, 2 visages ou plus ->
  `MULTIPLE_FACES` (422), exactement 1 -> recadrage avec marge de 25 %, mise de niveau des yeux
  si la cascade `haarcascade_eye` en trouve exactement deux (un par moitié du visage, inclinaison
  <= 30 degrés), sinon recadrage seul, puis 128 × 128 et normalisation. **Désactivée par défaut
  parce que les données de démonstration et d'évaluation sont des textures synthétiques : un vrai
  détecteur n'y trouve aucun visage** (40 textures sur 40 refusées en mode `required`), donc
  l'évaluation ne peut pas exercer la détection. La valeur est lisible dans
  `GET /admin/status` (`features.FACE_DETECTION`). Fiabilité de Haar mesurée sur les images
  publiques de scikit-image 0.26 : 1 visage trouvé sur `astronaut` (recadrage de ce visage en
  double : 2 visages), 0 visage sur 15 des 17 images sans visage, mais 1 faux positif sur `moon`
  et 3 sur `coins` ; sensible à la pose (visage incliné de -20 degrés non détecté, +20 détecté : asymétrique), pas de contrôle
  de vivacité.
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
- Décision : `face ≥ 0.9781` **et** `fingerprint ≥ 0.9072` **et**
  `final ≥ 0.9378`. Ces **seuils démo** viennent d'un jeu synthétique ;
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

Sur ce seul jeu synthétique, l'exécution versionnée donne, au seuil choisi,
0/40 essais authentiques refusés pour chaque modalité et pour la décision complète ;
0/300 imposteurs acceptés pour le visage et la fusion, mais 4/300 pour l'empreinte
(FAR 1,33 %, EER 0,67 %). **Cela ne
permet aucune conclusion sur les faux acceptés/rejetés chez des humains.**

### Scénario additif `degraded_conditions` (L3)

Inclus par défaut dans le même appel (`--skip-degraded` pour l'omettre ; il ne modifie
ni `test_results`, ni les seuils, ni les ROC). Sur les identités du split test, seules les
captures **probe** sont dégradées (enrôlement intact, mêmes tirages d'imposteurs que le
protocole, graine de dégradation 2027) : visage = bruit gaussien (sigma 10/25/50/80),
flou (rayon 1/2/3/4 px), occlusion rectangulaire (10/25/40 % de l'aire, 2:1, centrée,
bord haut ligne 64) ; empreinte = bruit (10/25/50/80) et contraste réduit (x0,5/0,25/0,1/0,05) ;
fusion avec une modalité dégradée, ou bruit sur les deux. Seuils : ceux du protocole
(= `config.py`), non recalibrés. Les probes refusées par le contrôle qualité sont comptées
(`fta_rate`, `quality_rejection_reasons`) ; `frr` porte sur les probes acquises,
`frr_including_fta` compte les refus qualité comme des rejets. Données synthétiques.
Ces résultats ne sont pas exposés par `GET /metrics` (filtrés).

La commande ne régénère pas la clé `legacy_single_modality_olivetti_socofing` : après un
nouveau calcul, la refusionner à l'identique dans `metrics.json`. Les SVG contiennent des
identifiants matplotlib aléatoires (différences d'octets sans changement de données) :
comparer les JSON.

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
