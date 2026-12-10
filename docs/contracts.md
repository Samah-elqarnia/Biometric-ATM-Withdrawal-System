# Contrats techniques

## Images

- Entrée : octets du fichier image (`bytes`) ; décodage en mémoire par Pillow.
- Formats acceptés : JPEG, PNG ou BMP.
- Taille maximale appliquée : 10 Mio par image (backend : HTTP 413 ; package :
  `INVALID_IMAGE`).
- Dimensions recommandées : 256 à 2048 pixels ; limites techniques du package :
  minimum 32 pixels et maximum 4096 pixels sur chaque axe.
- Une image trop petite, illisible, surexposée, sous-exposée ou très floue est rejetée.
- **Important** : le détecteur de visage et les extracteurs restent des
  *démonstrateurs*, pas des algorithmes d'identification biométrique réelle.

## Gabarits

- `extract_face_template` retourne un JSON sérialisé en UTF-8.
- `extract_fingerprint_template` retourne un JSON sérialisé en UTF-8.
- Les gabarits ne contiennent aucune image source.
- Les champs incluent une version de modèle et un vecteur numérique.
- Le package rejette une version incompatible ou un vecteur invalide/non fini.
- Le backend conserve uniquement les gabarits fournis au `TemplateCipher`,
  chiffrés en AES-256-GCM (étudiant 3 : `AesGcmTemplateCipher`, nonce par
  gabarit, données associées liées au sujet, à la modalité et à la version de
  clé). Le mode `TestOnlyCipher` (octets en clair) a été supprimé.

## Scores

Tous les scores sont normalisés dans `[0, 1]` :

- `face_score`
- `fingerprint_score`
- `final_score`

## Décision

Une vérification est acceptée uniquement si (seuils *démo* actuels
`Tv=0.9781`, `Te=0.9072`, `Tf=0.9378`, `w=0.5`) :

```text
face_score >= Tv
fingerprint_score >= Te
final_score >= Tf
```

## Erreurs normalisées

- `FACE_NOT_DETECTED` (aucun visage ; seulement avec `FACE_DETECTION=required`)
- `MULTIPLE_FACES` (deux visages ou plus ; seulement avec `FACE_DETECTION=required`)
- `FINGERPRINT_UNREADABLE`
- `LOW_IMAGE_QUALITY`
- `INVALID_IMAGE`
- `INVALID_TEMPLATE`
- `MODEL_ERROR`

## Répartition

Le backend doit appeler uniquement les fonctions publiques de `biometrics.api`.
Les scores ne sont pas renvoyés au navigateur. Cette API retourne les scores
en interne ; le backend ne retourne que la décision et `totp_required`.

## Contrat des routes

Ce fichier ne décrit que le contrat du package `biometrics`. Le contrat des routes HTTP du backend est dans deux autres fichiers, qui font référence :

- `docs/api.md` : routes, rôles, formats d'erreur, signature des requêtes DAB, codes et comportements à connaître ;
- `docs/openapi.json` : description OpenAPI générée par l'application (`app.openapi()`), versionnée avec le code.

Les deux fichiers sont tenus à jour à chaque ajout de route. Un test de dérive (`backend/app/tests/test_rbac_http.py`) vérifie que chaque route du backend exige exactement la permission documentée, et `docs/openapi.json` doit rester égal à `app.openapi()` : le comparer après toute modification de route, par exemple avec
`python -c "import json; from backend.app.main import create_app; print(json.load(open('docs/openapi.json')) == create_app().openapi())"`.
