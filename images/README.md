# Images de test (`images/`)

Ces images servent uniquement à **tester le pipeline localement**. Elles ne
sont pas versionnées : `.gitignore` ignore `*.png`, donc aucun visage ni
empreinte n'est commité.

## Provenance

| Dossier | Source | Fichier local |
|---|---|---|
| `faces/face_XX.png` | Olivetti Faces (AT&T), 64×64 niveaux de gris | `data/raw/olivetti.mat` |
| `fingerprints/finger_XX.png` | SOCOFing, sous-dossier `Real/` | `data/raw/socofing.zip` |

Régénération (télécharge d'abord les jeux de données) :

```bash
python scripts/download_datasets.py
python scripts/export_test_images.py --count 100
```

## Association `face_XX` ↔ `finger_XX`

`face_01` et `finger_01` forment **un seul client de test** : on les envoie
ensemble à `/enroll`, puis on les présente ensemble à `/verify`. Même logique
pour `face_02`/`finger_02`, etc.

Attention, cette association est **fonctionnelle, pas réelle** : Olivetti
(visages) et SOCOFing (empreintes) décrivent des personnes différentes et non
appariées. `pairs.csv` donne la source exacte de chaque fichier.

**Usage limité à la démonstration fonctionnelle.** L'association
Olivetti/SOCOFing ne sert qu'à exercer le parcours `/enroll` puis `/verify`
de bout en bout. Elle ne doit **jamais** servir au calcul de FAR/FRR/EER ni à
aucune conclusion de performance : une évaluation exige des modalités de la
même personne (§3.1 du document de répartition).

## Doublons de visages

Olivetti ne contient que 40 sujets. La sélection parcourt donc les sujets
avant de les réutiliser :

- `face_01` … `face_40` : 40 personnes différentes (capture 1) ;
- `face_41` … `face_80` : les mêmes 40 personnes, autre capture ;
- `face_81` … `face_100` : les 20 premières personnes, troisième capture.

`face_01` et `face_41` sont donc la **même personne** sur deux photos : utile
pour tester une vérification genuine avec une image différente de celle de
l'enrôlement. Les empreintes `finger_01` … `finger_100` proviennent, elles,
de 100 sujets SOCOFing distincts.

## Avertissement

Ces jeux de données publics sont académiques et historiques ; le détecteur et
les seuils du projet restent des démonstrateurs sans contrôle de vivacité.
Ne pas présenter ces images comme un système d'identification validé, ne pas
les publier, et supprimer la base de démonstration après les tests.
