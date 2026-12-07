# Pipeline biométrique et évaluation — état de la livraison

## Contrat et architecture

`biometrics.api` fournit extraction de deux gabarits (octets) et vérification
1:1 (scores + décision) sans dépendance au backend. Le backend ne conserve
pas les images, et **ne renvoie pas les scores** au navigateur. Les gabarits
ne contiennent pas les images mais nécessitent du chiffrement en base
(AES-256-GCM à intégrer par l'étudiant 3, chiffrement provisoire *test-only*).
La fusion est `Sfinal = w × Svisage + (1 − w) × Sempreinte` ; décision
`Svisage ≥ Tv ET Sempreinte ≥ Te ET Sfinal ≥ Tf`. Une modalité échouée ne
peut donc pas être compensée par l'autre ni par le TOTP.

## Prétraitements / modèles (ce qui existe réellement)

| Volet | Implémentation démo | Travail encore nécessaire |
|---|---|---|
| Visage | Décodage JPEG/PNG/BMP, EXIF, niveaux de gris, taille 128 × 128, normalisation, rejet contraste/exposition/flou extrêmes, descripteur pixel 32 × 32, score cosinus | Détecteur réel de zéro/plusieurs visages, recadrage/alignement, embedding de modèle tel qu'ArcFace/FaceNet, validation sur humains |
| Empreinte | Niveaux de gris, normalisation, contrôle de contraste et gradients, 256 blocs de 8 × 8 × 4 statistiques, score cosinus | Réduction du bruit/amélioration des crêtes validée, extracteur de minuties ou descripteur éprouvé, validation sur captures |
| Fusion | w réglé sur validation, trois seuils, tests de refus de chaque modalité | Seuils dérivés de captures consenties/appairées, évaluation de la vivacité et des biais |

Le pseudo-détecteur de `face/detection.py` ne prouve **pas** la présence d'un
visage : une texture structurée peut être traitée. Pas de téléchargement de
modèle ni de jeu humain à documenter, puisque aucun n'est intégré.

## Protocole exécuté (preuve limitée au logiciel)

Source et licence : textures synthétiques déterministes générées par ce
dépôt, aucune donnée personnelle, consentement humain sans objet. Une même
identité fictive fournit les deux modalités (pas de croisement artificiel
entre bases incompatibles). 40 identités fictives : 20 validation / 20 test
**sans chevauchement**, trois captures chacune (une enrôlée + deux probes).
Même paire enrôlement/probe pour le visage, l'empreinte et la fusion : par
split, 40 essais authentiques et 300 essais imposteurs (graine fixe 2026).

La validation sélectionne Tv/Te en minimisant FAR+FRR sur chaque modalité,
puis compare w=0.1…0.9 et Tf en minimisant FAR+FRR de la **décision à
trois seuils**. Les seuils retenus sur ce jeu synthétique uniquement :
**w=0.5, Tv=0.7879, Te=0.9784, Tf=0.8657**. La décision de l'API emploie
ces mêmes valeurs dans `biometrics/config.py`.

| Test synthétique | FAR | FRR | EER* |
|---|---:|---:|---:|
| Visage seul | 0/300 (0) | 0/40 (0) | 0 |
| Empreinte seule | 0/300 (0) | 0/40 (0) | 0 |
| Fusion avec les deux gardes | 0/300 (0) | 0/40 (0) | 0 |

* EER est le croisement interpolé FAR=FRR sur la courbe ROC du test,
**indépendant** du seuil opérationnel. Pour la fusion, ROC contrainte
obtenue en faisant varier Tf en gardant Tv/Te fixes ; si les courbes ne
se croisent pas, la valeur est `null`, jamais une moyenne arbitraire.

`biometrics/evaluation/results/metrics.json` expose la provenance, le nombre
d'essais, les seuils et les métriques. Les courbes tracées sont en
`roc_{face,fingerprint,fusion}.svg` et les points en JSON (aucune image
biométrique). Cette validation **ne prouve aucun FAR/FRR/EER humain** :
elle démontre seulement que le code et les mesures utilisent les mêmes
essais et la même règle de décision. Avec 40 essais positifs et 300
négatifs synthétiques, 0 erreur observée n'est pas une garantie de sûreté.

## Tests / risques résiduels

`python -m pytest -q biometrics/tests` couvre 24 cas : formats rejetés,
limite 10 Mio, image invalide/vide, flou, éclairage, gabarit/version
corrompus, normalisation, qualité d'empreinte, seuils, trois gardes,
FAR/FRR/EER, ROC contrainte et séparation par identité. Le bruit sur
l'empreinte est testé ici ; les faux visage/empreinte via deux identités
fictives sont testés dans les tests HTTP du backend (`backend/app/tests/`).

**Blocage avant toute donnée réelle** : recueillir un jeu visage+empreinte
apparié et consenti, documenter origine/licence/consentement, remplacer le
pseudo-détecteur et les extracteurs, recalibrer sur une validation distincte
des identités test, analyser présentation frauduleuse et biais. Le loader
`--manifest` accepte ces données depuis `datasets/` ignoré par Git ; aucune
image/clé ni résultat nominatif ne doit être versionné. L'ensemble du
backend reste *fail-closed* sans authentification/encryption réelle.

## Reproduire

```bash
pytest -q biometrics/tests
python biometrics/examples/demo.py
python scripts/download_datasets.py
python scripts/run_experiments.py
python biometrics/examples/real_dataset_demo.py
```
