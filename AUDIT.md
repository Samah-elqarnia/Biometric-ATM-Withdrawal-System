# AUDIT.md : audit avant intégration (étudiant 4)

- **Date** : 8 décembre 2026. **Branche** : `feature/frontend`. **Base** : `ae962c3` (merge `feature/securite`).
- **Référentiels** : `docs/Repartition_projet_biometrique.pdf` (sections 1 à 9) et `docs/Projet_Système biométrique multimodal_v2.0.0.pdf`.
- **Méthode** : audit en lecture seule, dans un venv jetable, avec des PostgreSQL 16 jetables sous Docker et le backend réel servi par uvicorn : exécution des tests, appels des routes avec curl, lecture du code.
- **État du dépôt** : aucun fichier suivi n'a été modifié pendant l'audit initial. Les sections 2 à 4 portent ensuite les statuts mis à jour en fin de phase 2, puis après les travaux de la branche `feature/exigences-completes` (`GET /admin/status`, signature du corps du DAB, état de sécurité persistant, `POST /identify`, listener mTLS, TLS interne, react-router-dom 7, tests e2e Playwright). Les lignes de statut correspondantes sont signalées « branche exigences-completes ».

Légende :
- **Gravité** : BLOQUANT (le frontend ne peut pas fonctionner), IMPORTANT (non conforme au document ou au sujet), MINEUR.
- **Effort** : FACILE (moins de 15 min, quelques lignes) ou DIFFICILE.
- **Preuve** : *VÉRIFIÉ* signifie exécuté, *LU* signifie constaté en lisant le code.

---

## 0. Résultats des tests (audit initial, 8 décembre 2026)

| Suite | Commande | Résultat |
|---|---|---|
| Biométrie (É1) | `pytest -q biometrics/tests` | **24 passed** |
| Backend (É2), SQLite | `pytest -q backend/app/tests` | **20 passed, 1 skipped** (le test PostgreSQL est ignoré sans base) |
| Backend (É2), PostgreSQL | `TEST_DATABASE_URL=… pytest backend/app/tests/test_postgres_concurrency.py` | **1 passed** (deux débits concurrents donnent un seul débit) |
| Sécurité (É3) | `pytest -q security/tests` | **58 passed** |
| Flux sécurisé | `pytest backend/app/tests/test_security_flow.py` | **6 passed** |
| Migrations | `alembic upgrade head`, puis `downgrade base`, puis `upgrade head` | OK (`0002_security (head)`) |
| Parcours HTTP réel | connexion, enrôlement, défi, `/verify`, TOTP, `/withdrawals/authorize` | **OK de bout en bout** (transaction acceptée) |
| OpenAPI | comparaison de `docs/openapi.json` avec `app.openapi()` | **identique** (18 routes) |

**Aucun test n'échoue.** Les problèmes ci-dessous sont des écarts de conformité et d'utilisabilité, pas des régressions.

---

## 1. Points bloquants pour mon frontend

### B1. Pas de CORS sur le backend : étudiant 2, `backend/app/main.py:1-13`
- **Problème** : il n'y a aucun `CORSMiddleware`. Un frontend Vite servi sur `:5173` ou `:5174` ne peut donc rien appeler en origine croisée.
- **Preuve VÉRIFIÉE** : `curl -i -X OPTIONS http://127.0.0.1:18000/auth/login -H 'Origin: http://localhost:5173' -H 'Access-Control-Request-Method: POST' -H 'Access-Control-Request-Headers: authorization,content-type'` renvoie `405 Method Not Allowed` sans aucun en-tête `Access-Control-*`. Même résultat sur `/enroll` et `/verify`.
- **Gravité** : BLOQUANT seulement si le frontend tourne sur une autre origine. **Effort** : FACILE.
- **DÉCISION : JE PEUX CORRIGER MOI-MÊME, sans toucher au backend.** Les deux interfaces seront servies sur la **même origine** que l'API, via nginx en production et le proxy de Vite en développement (`server.proxy`). C'est d'ailleurs ce que prévoit la section 6.4 (« nginx.conf : redirection vers l'API »). Je préviens tout de même l'étudiant 2 : un `CORSMiddleware` piloté par `CORS_ORIGINS` reste une bonne pratique.

- **Statut** : ✅ contourné (même origine) et ✅ corrigé par l'étudiant 4 (G6, `fix(backend): 2-decimal amounts, optional CORS…`) : `CORS_ORIGINS` facultatif.

### B2. Le portail ne reçoit jamais `account_id` ni `template_id` : étudiant 2, `backend/app/schemas/client.py:6-17` et `backend/app/routers/clients.py`
- **Problème** : `ClientOut` ne contient ni l'identifiant du compte ni celui du gabarit. Or ces routes attendent l'un ou l'autre :
  - `POST /accounts/{account_id}/suspend` et `POST /accounts/{account_id}/reactivate` attendent l'**identifiant du compte** ;
  - `PUT /templates/{template_id}` et `DELETE /templates/{template_id}` attendent celui du gabarit ;
  - `POST /auth/approval` et `POST /withdrawals/alternative` attendent `account_id`.

  Seul `/auth/challenge` (côté DAB) renvoie `account_id`. Les écrans « Suspension », « Retrait de secours » et « Révocation » sont donc impossibles à réaliser depuis l'interface. La fiche client n'expose pas non plus de solde ni d'historique, alors que la section 6.1 demande un « historique autorisé ».
- **Preuve VÉRIFIÉE** :
  - `GET /clients/<id>` renvoie `200 {"id","first_name","last_name","cnie","phone","email","status","consent_at","created_at"}`.
  - `POST /accounts/<client_id>/suspend` renvoie `404 {"detail":"Account not found"}`.
  - Pour tester la suspension, l'auditeur a dû lire `accounts.id` directement en base avec psql.
- **Gravité** : BLOQUANT pour ces trois écrans. **Effort** : FACILE (ajout de champs dans le schéma et la requête ; pas de migration).
- **DÉCISION : À RENVOYER à l'étudiant 2 (prioritaire).** Si l'étudiant 2 n'est pas disponible avant le 10 décembre, **JE PEUX CORRIGER MOI-MÊME avec votre validation** : la modification est additive (`account_id`, `account_status`, `template_id`, `template_status`, jamais les octets du gabarit), puis il faudrait régénérer `docs/openapi.json`. En attendant, je développe tous les autres écrans.

- **Statut** : ✅ corrigé par l'étudiant 4 (G1, `60a952b` (déjà commité)) : `account_id`, `template_id`, solde, plafond et `GET /clients/{id}/transactions`.

### B3. Le DAB ne s'authentifie que par signature HMAC, et aucun proxy signeur n'est livré : étudiant 3 (conception), étudiant 4 (intégration)
- **Fichiers** : `backend/app/security_boundary.py:101` (`get_atm`), `:132` (`require_signed_transaction`) et `security/authentication/atm_auth.py:32-38`.
- **Problème** : les quatre routes du DAB (`/auth/challenge`, `/verify`, `/auth/totp/verify`, `/withdrawals/authorize`) exigent quatre en-têtes signés :
  - `X-ATM-ID` ;
  - `X-ATM-Timestamp` ;
  - `X-ATM-Nonce` ;
  - `X-ATM-Signature = hex(HMAC-SHA256(secret, atm_id\nts\nnonce\nMÉTHODE\nchemin))`.

  `/withdrawals/authorize` exige en plus `X-Transaction-Signature`, signé avec le même secret. Le document interdit tout secret du DAB dans React (§5.2). Le backend **ne lit aucune identité mTLS** transmise par un proxy (aucune occurrence de `X-SSL-*` ou `X-Client-*`). Le rapport de l'étudiant 3 (`docs/rapport/03_securite_conformite/README.md:277-281`) mentionne « un petit proxy signeur pour le DAB simulé », mais il n'est pas livré. Le certificat client `atm-demo-01` produit par `scripts/generate_test_certs.sh` n'est utilisé par aucun code.
- **Preuve VÉRIFIÉE** :
  - Sans en-têtes : `401 {"detail":{"code":"authentication_failed","message":"Missing ATM authentication headers"}}`.
  - Avec un JWT d'agent à la place : même 401.
  - Avec une signature reproduite côté serveur (scratchpad `aud4/atm_headers.py`) : 200.
- **Gravité** : BLOQUANT pour l'interface DAB. **Effort** : DIFFICILE (un nouveau composant, sans modifier le backend).
- **DÉCISION : JE PEUX LE FAIRE MOI-MÊME, dans mon périmètre (`deploy/`), sans modifier le code de l'étudiant 3.** Je propose d'ajouter `deploy/atm-signer/`, un petit service d'environ 60 lignes qui détient `ATM_ID` et `ATM_SECRET` lus dans l'environnement :
  - il ajoute les en-têtes `X-ATM-*` et calcule `X-Transaction-Signature` (montant à 2 décimales) ;
  - il est placé derrière nginx en **mTLS de test**, avec le certificat client du DAB émis par la CA de `generate_test_certs.sh` et importé dans le navigateur au format `.p12` (généré dans `deploy/`) ;
  - le navigateur appelle `/atm-api/*` sur la même origine et ne voit jamais le secret.

  Ce dossier n'est pas dans l'arborescence de la section 6.3, d'où le besoin de **votre validation**. Il faut aussi informer l'étudiant 3 de la limite résiduelle : le montant n'est protégé qu'entre le signeur et le backend.
- **Statut (fin de phase 2)** : ✅ partiellement résolu. `deploy/atm-signer/` est livré : il détient `ATM_ID` et `ATM_SECRET` et signe les quatre routes du DAB, le navigateur ne voit jamais le secret. **Le mTLS n'est PAS livré** et aucun `.p12` n'est généré : le DAB est joint par nginx en HTTPS simple (certificat serveur de test), et le certificat client `atm-demo-01` reste inutilisé. Le texte « en mTLS de test » ci-dessus est la proposition initiale, non réalisée. Les textes signés sont documentés avec un exemple vérifiable (G12, `docs/api.md`).
- **Mise à jour (branche exigences-completes)** : un **listener mTLS** distinct existe maintenant (R-023, R-134) : port 8443 du conteneur nginx, publié sur `127.0.0.1:8444` (`MTLS_PORT`), certificat client obligatoire, quatre routes DAB seulement. Il s'ajoute au HMAC du signer sans le remplacer, et le listener public 443 n'exige toujours aucun certificat client. Les certificats sont **de test** (`deploy/nginx/gen-mtls-certs.sh`) : pas de PKI de production, pas de révocation ni de rotation. Le certificat `atm-demo-01` de `generate_test_certs.sh` reste inutilisé. Le corps de la requête est désormais couvert par `X-ATM-Signature` (voir E3-5). Statut actuel : ✅ résolu pour le périmètre de démonstration, avec les limites ci-dessus.

---

## 2. Étudiant 1 : biométrie (`biometrics/`)

Conformes (VÉRIFIÉ) :
- **API** : les 3 fonctions publiques ont les bonnes signatures (`api.py:16-61`). `verify_biometrics` renvoie `face_score`, `fingerprint_score`, `final_score` et `decision`.
- **Règle des trois seuils** (`fusion/decision.py:16-20`) : avec visage 0,99 et empreinte 0,90, le score final vaut 0,945 (supérieur à Tf), et la décision est pourtant **rejected**.
- **Seuils** : `config.py` (w = 0,5, Tv = 0,7879, Te = 0,9072, Tf = 0,8284 depuis le lot L2 empreinte ; valeurs initiales de l'audit : Te = 0,9784, Tf = 0,8657) correspond à `metrics.json`, et l'évaluation relancée retrouve ces valeurs.
- **Erreurs normalisées** : `INVALID_IMAGE`, `LOW_IMAGE_QUALITY`, `FINGERPRINT_UNREADABLE` et `INVALID_TEMPLATE` sont bien levées.
- **Évaluation** : FAR, FRR et EER calculés pour le visage seul, l'empreinte seule et la fusion, avec des identités séparées.
- **README et données** : le README est honnête sur les limites, et aucune image ni aucun modèle n'est suivi par Git.

| # | Fichier:ligne | Problème et preuve | Gravité | Effort | Décision | Statut |
|---|---|---|---|---|---|---|
| E1-1 | `face/feature_extraction.py:14`, `face/detection.py:9-15` | Pas d'ArcFace ni de FaceNet : l'« embedding » est l'image sous-échantillonnée en 32×32. Le détecteur ne rejette rien en pratique (VÉRIFIÉ : 0 rejet sur 300 essais, et du **bruit aléatoire** produit un gabarit). C'est reconnu dans `README.md:4-8`. | IMPORTANT | DIFFICILE | À RENVOYER à l'étudiant 1 | ✅ partiellement, lot L1 (S-050/R-037) : le descripteur n'est plus l'image 32×32 mais un histogramme LBP uniforme 8×8 (3776 valeurs, test de non-réversibilité) ; pas d'ArcFace/FaceNet (licences non commerciales, somme de contrôle invérifiable ici, données = textures) ; détection de visage opt-in (R-057) ; le bruit aléatoire reste accepté par le contrôle visage sans détection |
| E1-2 | `errors.py` | Aucune erreur « plusieurs visages », alors que §3.4 demande de « rejeter zéro ou plusieurs visages ». VÉRIFIÉ : une image à deux formes n'est rejetée que pour flou. | IMPORTANT | DIFFICILE | À RENVOYER à l'étudiant 1 | ✅ lot L1 : `MultipleFacesError` (`MULTIPLE_FACES`, 422) levée par `detect_faces` (cascade Haar OpenCV), **opt-in** (`FACE_DETECTION=required`, défaut `off`) car les données de démonstration sont des textures sans visage ; tests sur photos publiques réelles |
| E1-3 | `fingerprint/feature_extraction.py:15-23`, `fingerprint/preprocessing.py:8-20` | Pas de minuties, pas de débruitage ni d'amélioration des crêtes (LU, reconnu dans `README.md:39-41`). | IMPORTANT | DIFFICILE | À RENVOYER à l'étudiant 1 (au minimum, à déclarer « non réalisé » dans la matrice) | ⏳ reste à faire, non touché |
| E1-4 | `evaluation/results/metrics.json:87` et `:604` | Les clés `face` et `fingerprint` sont des restes d'un ancien protocole (Olivetti/SOCOFing, seuil 0,75). VÉRIFIÉ en relançant `experiments` : `extra keys in committed: {'face','fingerprint'}`. | IMPORTANT | FACILE | À RENVOYER à l'étudiant 1 | ✅ isolé par l'étudiant 4 (baaed79) sous `legacy_single_modality_olivetti_socofing`, non servi par `GET /metrics`, à valider par l'étudiant 1 |
| E1-5 | `evaluation/results/rapport_resultats.md`, `face_roc.json`, `fingerprint_roc.json` | Fichiers obsolètes. Le rapport renvoie vers des PNG absents et parle d'un seuil de 0,75 et de l'absence de séparation validation/test, ce qui contredit `docs/rapport/01_pipeline_evaluation/README.md:36-46`. | IMPORTANT | FACILE | À RENVOYER à l'étudiant 1 | ✅ marqué obsolète par l'étudiant 4 (113b975), à valider par l'étudiant 1 ; `metrics.json` non touché (E1-4 ouvert) |
| E1-6 | `scripts/run_experiments.py:27, 223-237` | Le script écrase `metrics.json` dans un autre format, ce qui ferait échouer `test_evaluation.py:33-40`. Le README le recommande pourtant (`README.md:76`). (LU) | IMPORTANT | FACILE | À RENVOYER à l'étudiant 1 | ✅ corrigé par l'étudiant 4 (a7887ca), à valider par l'étudiant 1 |
| E1-7 | `images/README.md:21-28`, `images/pairs.csv` | Les visages Olivetti sont associés aux empreintes SOCOFing. §3.1 interdit ce type d'association pour l'évaluation : il faut préciser « démonstration fonctionnelle uniquement, jamais pour FAR/FRR ». | IMPORTANT | FACILE | À RENVOYER à l'étudiant 1 | ✅ documenté par l'étudiant 4 (5dff530), à valider par l'étudiant 1 |
| E1-8 | `evaluation/experiments.py:79-95` | Évaluation uniquement sur textures synthétiques, d'où des taux nuls ou quasi nuls (empreinte : FAR 1,33 %, EER 0,67 %). C'est déclaré (`status: synthetic_demonstration`), mais il faut en parler au rapport. | IMPORTANT | DIFFICILE | À RENVOYER à l'étudiant 1 (texte du rapport) | ⏳ reste à faire, non touché |
| E1-9 | `config.py:1-13` | Pas de chemin de modèle (`FACE_MODEL_PATH`…), alors que §3.4 en demande. | MINEUR | FACILE | À RENVOYER à l'étudiant 1 | ⏳ reste à faire, non touché |
| E1-10 | `README.md:74`, rapport `:81-82` | `python biometrics/examples/demo.py` échoue avec `ModuleNotFoundError: biometrics` si on n'a pas fait `pip install -e .` (VÉRIFIÉ). | MINEUR | FACILE | À RENVOYER à l'étudiant 1 | ✅ documenté par l'étudiant 4 (a7887ca, `biometrics/README.md`), à valider par l'étudiant 1 |
| E1-11 | `examples/demo.py:26-36` | La démo vérifie avec les mêmes images que l'enrôlement (scores de 1,0) et ne montre aucun imposteur. | MINEUR | FACILE | À RENVOYER à l'étudiant 1 | ✅ corrigé par l'étudiant 4 (bdc3fc3), à valider par l'étudiant 1 |
| E1-12 | `image_io.py:23-24` | Une image de plus de 4096 px renvoie `LOW_IMAGE_QUALITY` au lieu de `INVALID_IMAGE`. | MINEUR | FACILE | À RENVOYER à l'étudiant 1 | ⏳ reste à faire, non touché |
| E1-13 | `fusion/score_normalization.py`, `pyproject.toml` | La normalisation n'est pas utilisée par l'API (elle est faite dans `matching.py:11`). `matplotlib` et `scipy` ne sont pas déclarés dans `pyproject`. | MINEUR | FACILE | À RENVOYER à l'étudiant 1 | ✅ extras optionnels déclarés par l'étudiant 4 (dcfe3dc), à valider par l'étudiant 1 ; normalisation non utilisée par l'API : laissé ouvert |

**Effet sur la démonstration** : le module accepte n'importe quelle texture comme visage, et il n'a pas été testé sur de vraies photos. Pour une démonstration reproductible, j'utiliserai les **captures synthétiques** générées comme dans `backend/app/tests/conftest.py`, avec une identité correcte et une identité « fausse ».

---

## 3. Étudiant 2 : backend (`backend/`)

Conformes (VÉRIFIÉ) :
- **Schéma de la base** : tables, `NUMERIC(14,2)`, `idempotency_key` UNIQUE, `subject_links` présente.
- **Routes** : toutes celles de la table 4.2, sauf `/identify` qui est facultative.
- **Retrait** : débit atomique (`with_for_update`) et idempotence.
- **Réponse de `/verify`** : `{verification_id, decision, totp_required}` uniquement, **aucun score**.
- **Réponse d'enrôlement** : `{status, message, client_id, totp_uri}`.
- **Données sensibles** : aucun gabarit dans `/clients`, aucune image brute stockée, gabarits en base visiblement aléatoires (AES-GCM).
- **Cycle de vie** : suspension, réactivation, mise à jour et révocation, avec refus après révocation.
- **Autres** : seed idempotent, CI avec un job PostgreSQL.

| # | Fichier:ligne | Problème et preuve | Gravité | Effort | Décision | Statut |
|---|---|---|---|---|---|---|
| E2-1 | `main.py:1-13` | Pas de CORS : voir **B1**. | BLOQUANT (contourné) | FACILE | JE PEUX CORRIGER MOI-MÊME par la même origine (nginx et Vite) ; je préviens l'étudiant 2 | ✅ corrigé par l'étudiant 4 (G6, `fix(backend): 2-decimal amounts, optional CORS…`) ; ✅ contourné aussi par la même origine |
| E2-2 | `schemas/client.py:6-17` | `account_id`, `template_id`, solde et historique absents : voir **B2**. | BLOQUANT | FACILE | À RENVOYER à l'étudiant 2 (sinon correction par moi après votre validation) | ✅ corrigé par l'étudiant 4 (G1, `60a952b` (déjà commité)) |
| E2-3 | `services/withdrawal_service.py:39-71, 91-112` | La limite de 3 essais s'applique **par défi** et non par client. VÉRIFIÉ : 3 refus, un 4e essai en 409, puis un nouveau défi accepté immédiatement, 3 refus de plus, et enfin une acceptation, soit 6 échecs sans blocage. Le 3e refus renvoie la même réponse que le 1er, donc le DAB ne peut pas orienter le client vers le secours (§7, « échecs répétés »). | IMPORTANT | DIFFICILE | À RENVOYER aux étudiants 2 et 3 | ✅ corrigé par l'étudiant 4 (G5, `fix(backend): limit biometric failures per client…`) |
| E2-4 | `services/enrollment_service.py:56`, `seed.py:33-36` | Un client enrôlé depuis l'interface a un solde de 0 DH, et aucune route ne permet de l'alimenter. VÉRIFIÉ : retrait après enrôlement → `409 Insufficient balance`. Il faut relancer le seed, qui **remet à zéro** les autres comptes de démonstration. | IMPORTANT (démo) | FACILE | À RENVOYER à l'étudiant 2 (`DEMO_INITIAL_BALANCE`) ; en attendant, `docs/demo.md` relancera le seed | ✅ corrigé par l'étudiant 4 (G2, `fix(backend): configurable fictional opening balance…`) |
| E2-5 | `services/*.py`, `routers/*.py` | Trois formats d'erreur coexistent : `{"detail":"texte"}`, `{"detail":{"code","message"}}` et la liste de validation Pydantic. VÉRIFIÉ : `409 {"detail":"CNIE already enrolled"}` à côté de `401 {"detail":{"code":"authentication_failed",…}}`. | IMPORTANT | FACILE | À RENVOYER à l'étudiant 2 ; mon `api.js` gère les trois formes en attendant | ✅ corrigé par l'étudiant 4 (G3, `fix(backend): single {code, message} error format…`) |
| E2-6 | `account_service.py:75-107`, `withdrawal_service.py:151-204` | Les retraits refusés (solde, plafond, liaison, TOTP requis) ne sont **pas journalisés**, alors que §1.3 étape 8 et §5.2 l'exigent. VÉRIFIÉ : aucun `withdrawal_refused` dans `audit_events`. | IMPORTANT | FACILE | À RENVOYER aux étudiants 2 et 3 | ✅ corrigé par l'étudiant 4 (G4, `fix(backend): audit refused withdrawals…`) ; les refus levés hors des services restent ⏳ |
| E2-7 | `enrollment_service.py:61-64` | L'événement `enrollment_created` écrit à la fois `subject_id` (pseudonyme) et `detail=client.id`. Le journal **relie donc le pseudonyme à l'identité**, ce qui annule l'intérêt de `subject_links`. VÉRIFIÉ dans `audit_events`. | IMPORTANT | FACILE | À RENVOYER à l'étudiant 2 | ✅ corrigé par l'étudiant 4 (G4, `fix(backend): audit refused withdrawals…`) ; anciens événements non réécrits |
| E2-8 | `routers/clients.py:125-129` | Pas de pagination ni de route pour l'historique des transactions d'un client, alors que §6.1 demande un « historique autorisé ». | IMPORTANT | FACILE | À RENVOYER à l'étudiant 2 (à regrouper avec B2) | ✅ corrigé par l'étudiant 4 (G1, `60a952b` (déjà commité)) |
| E2-9 | `config.py:22-23`, `withdrawal_service.py:359` | Le délai de 120 s du défi est revérifié au moment de l'autorisation. Biométrie, TOTP et retrait doivent donc tenir en 120 s ; la session de 180 s n'apporte rien. | MINEUR | FACILE | À RENVOYER à l'étudiant 2 (à documenter au minimum) | ✅ documenté par l'étudiant 4 (189190c, `docs/api.md`), à valider par l'étudiant 2 ; délai configurable (P2-009) |
| E2-10 | `withdrawal_service.py:56` | Le solde et le plafond ne sont contrôlés qu'à la fin. VÉRIFIÉ : 1600 DH → défi accepté, biométrie acceptée, TOTP accepté, puis `409 Daily limit exceeded`. | MINEUR | FACILE | À RENVOYER à l'étudiant 2 | ⏳ reste à faire |
| E2-11 | sérialisation des réponses | Le montant est renvoyé tantôt `"500"`, tantôt `"500.00"`. | MINEUR | FACILE | À RENVOYER à l'étudiant 2 | ✅ corrigé par l'étudiant 4 (G6, `fix(backend): 2-decimal amounts, optional CORS…`) |
| E2-12 | `routers/verification.py:30`, `docs/api.md` | `verification_id` est la valeur à renvoyer comme `session_id`, et ce n'est pas documenté. | MINEUR | FACILE | À RENVOYER à l'étudiant 2 | ✅ corrigé par l'étudiant 4 (G6, `fix(backend): 2-decimal amounts, optional CORS…`) |
| E2-13 | `alembic/versions/0002_security.py:163` | `alembic check` renvoie `FAILED … modify_nullable audit_events.sequence`. | MINEUR | FACILE | À RENVOYER à l'étudiant 2 | ⏳ reste à faire (migration dédiée) |
| E2-14 | `models/*.py` | Les identifiants sont en `VARCHAR(36)` et non en `UUID`, et il n'y a pas de `CHECK (balance >= 0)`. | MINEUR | DIFFICILE | À RENVOYER à l'étudiant 2 (à justifier dans le rapport) | ⏳ reste à faire |
| E2-15 | `lifecycle_service.py:43-71` | La révocation met les gabarits à zéro sans supprimer la ligne, il n'y a pas de suppression réelle et une CNIE révoquée ne peut pas être réenrôlée (409). `PUT /templates` ne met pas à jour `model_version`. | MINEUR | FACILE (à documenter) | À RENVOYER à l'étudiant 2 | ✅ suppression de client ajoutée par l'étudiant 4 (b35ecb9, `DELETE /clients/{id}`), à valider par l'étudiant 2 ; ⏳ reste : une CNIE révoquée non supprimée n'est pas réenrôlable, `model_version` non mis à jour |
| E2-16 | `docs/contracts.md:22-24` | Le document parle encore d'un `TemplateCipher` « provisoire ». | MINEUR | FACILE | À RENVOYER à l'étudiant 2 | ✅ corrigé par l'étudiant 4 (G6, `fix(backend): 2-decimal amounts, optional CORS…`) |
| E2-17 | — | `POST /identify` est absent (route facultative). | MINEUR | — | À mentionner dans le rapport | ✅ ajoutée sur la branche exigences-completes (S-039, R-081) : identification 1:N **désactivée par défaut** (`ENABLE_IDENTIFICATION=0`, 404 sinon), superviseur seulement (permission `identify_subject`), 5 requêtes par minute et par utilisateur, jamais relayée côté DAB, meilleur candidat accepté seulement (pseudonyme et score), journal `identify_attempt` / `identify_match` ; risque documenté dans `security/README.md`. À valider par l'étudiant 2 |

---

## 4. Étudiant 3 : sécurité (`security/` et son intégration)

Conformes (VÉRIFIÉ) :
- **JWT** : HS256 imposé, `exp`/`iss`/`aud`/`jti`, durée de 900 s, rôle revérifié en base à chaque requête.
- **Mots de passe** : Argon2id.
- **Chiffrement** : AES-256-GCM réellement branché (`template_cipher.py:60-64`, injecté dans `enrollment`, `verification` et `templates`), nonce de 12 octets, tag vérifié, AAD, clés versionnées hors base et hors Git.
- **Anti-rejeu** : le défi est lié au client, au compte, au montant et au DAB ; il est à usage unique (409 au rejeu) ; le nonce du DAB est à usage unique.
- **TOTP** : seuil `TOTP_THRESHOLD_DH`, secret chiffré, code non réutilisable, lié à la session ; il ne remplace pas une biométrie refusée.
- **Journal** : chaînage HMAC avec `/audit/integrity` (`valid: true`), sans score ni gabarit.
- **Documentation et Git** : OpenAPI à jour ; aucun secret ni certificat dans Git ; `.env.example` sans valeurs.

| # | Fichier:ligne | Problème et preuve | Gravité | Effort | Décision | Statut |
|---|---|---|---|---|---|---|
| E3-1 | `security_boundary.py:101-161`, rapport `03…/README.md:277-281` | Authentification du DAB par HMAC uniquement, sans proxy signeur ni mTLS : voir **B3** (signer livré en phase 2, mTLS non livré). | BLOQUANT | DIFFICILE | JE PEUX LE FAIRE MOI-MÊME dans `deploy/atm-signer/`, avec votre validation ; j'informe l'étudiant 3 | ✅ résolu pour la démonstration : signer livré (`deploy/atm-signer/`) ; listener **mTLS** livré sur la branche exigences-completes (`127.0.0.1:8444`, certificats de test, R-023/R-134) ; pas de mTLS sur le listener 443 ni sur les liens internes |
| E3-2 | `security/authorization/roles.py:16-19`, `routers/audit.py:17,24` | Il n'existe **pas de rôle Auditeur/DPO** : `GET /audit/events` est réservé à `admin`, alors que §5.1 et §4.2 attribuent cette lecture à l'auditeur et privent l'admin des données. La matrice `ROLE_PERMISSIONS` (`roles.py:23-42`) **n'est utilisée par aucune route** et contredit les gardes réels : elle donne `VIEW_CLIENTS` à l'admin, qui reçoit pourtant 403, et `ISSUE_APPROVAL` à l'agent. Enfin, `test_rbac.py` ne teste aucun code HTTP 403. VÉRIFIÉ : agent et superviseur → 403, admin → 200. | IMPORTANT | DIFFICILE | À RENVOYER à l'étudiant 3 | ✅ corrigé par l'étudiant 4 (G8, `fix(securite): add auditor role…`) |
| E3-3 | `routers/auth.py:36, 55` | `LOGIN_IP_LIMITER` (20 requêtes par 5 min) compte aussi **les connexions réussies** et n'est jamais remis à zéro. VÉRIFIÉ : 20 connexions réussies → 200, puis 429. Derrière nginx, tout le personnel partage la même IP, donc l'agence entière se retrouve bloquée. | IMPORTANT | FACILE | À RENVOYER à l'étudiant 3 ; en attendant, mes tests réutilisent les jetons | ✅ corrigé par l'étudiant 4 (G7, `fix(securite): count only failed logins…`) ; `X-Forwarded-For` non lu, voir `--proxy-headers` |
| E3-4 | `withdrawal_service.py:91-112` | Limitation des 3 échecs incomplète : pas de temporisation ni de blocage par client, et `challenge_blocked` n'est pas journalisé dans la branche « refus biométrique » (voir E2-3). | IMPORTANT | DIFFICILE | À RENVOYER aux étudiants 3 et 2 | ✅ corrigé par l'étudiant 4 (G5, `fix(backend): limit biometric failures per client…`) |
| E3-5 | `atm_auth.py:32-38` | La signature du DAB ne couvre ni le corps ni la chaîne de requête. VÉRIFIÉ : un corps modifié après signature (`amount` 999) est accepté (200) sur `/auth/challenge`. Le montant reste protégé au débit par `X-Transaction-Signature`. | IMPORTANT | DIFFICILE | À RENVOYER à l'étudiant 3 | ✅ corrigé sur la branche exigences-completes : `X-ATM-Signature` couvre le SHA-256 du corps brut (sixième champ du texte signé, `\n`), recalculé par le signer sur le tampon exact transmis ; ancien format à cinq champs refusé ; vecteur vérifié en Python et en Node. **Reste** : la chaîne de requête n'est pas signée (refusée en amont par nginx et par le signer). À valider par l'étudiant 3 |
| E3-6 | `jwt_handler.py:76`, `authentication.py:52-59` | Pas de `/auth/logout`, `jti` jamais vérifié, pas de `/auth/me`. Le jeton d'approbation superviseur reste réutilisable pendant 120 s. | IMPORTANT | DIFFICILE | À RENVOYER à l'étudiant 3 | ✅ corrigé par l'étudiant 4 (G10, `fix(securite): add /auth/logout…`) ; usage unique du jeton d'approbation ⏳ |
| E3-7 | `auth.py:285-288` | Sans clés configurées, `/auth/login` renvoie **500** au lieu de 503, et l'application démarre quand même. VÉRIFIÉ. L'événement d'audit est écrit avant l'émission du jeton. | MINEUR | FACILE | À RENVOYER à l'étudiant 3 | ✅ corrigé par l'étudiant 4 (G9, `fix(securite): 503 on missing keys…`) ; pas de contrôle au démarrage, volontairement |
| E3-8 | `enrollment_service.py:70` | Le libellé de l'URI TOTP (`otpauth://…:CNIE`) contient la **CNIE**. VÉRIFIÉ. | MINEUR | FACILE | À RENVOYER aux étudiants 3 et 2 | ✅ corrigé par l'étudiant 4 (G9, `fix(securite): 503 on missing keys…`) |
| E3-9 | `auth.py:99` | TOTP limité à 5 essais par minute et par session, sans blocage de la session ; le code 429 n'est pas journalisé. | MINEUR | FACILE | À RENVOYER à l'étudiant 3 | ✅ journalisation du 429 corrigée (d4ee80d) et blocage de la session après 3 échecs TOTP ajouté (6badb33), à valider par l'étudiant 3 ; limite 5/min inchangée |
| E3-10 | `security/config.py:96-98`, `.env.example:15` | `SECURITY_HMAC_KEY` est exigée mais jamais utilisée. | MINEUR | FACILE | À RENVOYER à l'étudiant 3 | ✅ corrigé par l'étudiant 4 (G12, `fix(securite): document ATM canonical strings…`) |
| E3-11 | `security/README.md:17`, rapport lignes 32 et 53 | La documentation présente la chaîne signée avec `\|` alors que le code utilise `\n`. Le montant doit être écrit avec 2 décimales dans `X-Transaction-Signature` : VÉRIFIÉ, `"300"` donne `422 integrity_failure`, alors que `"300.00"` donne 200. Ce n'est pas documenté. | MINEUR | FACILE | À RENVOYER à l'étudiant 3 | ✅ corrigé par l'étudiant 4 (G12, `fix(securite): document ATM canonical strings…`) |
| E3-12 | `scripts/generate_test_certs.sh` | Pas de fichier `.p12` à importer dans un navigateur, et le CN `atm-demo-01` ne correspond à aucun `atm_devices.id`. VÉRIFIÉ sur une copie jetable. | MINEUR | FACILE | JE PEUX CORRIGER MOI-MÊME dans `deploy/` (export `.p12`, sans modifier le script de l'étudiant 3) | ⏳ non livré : aucun `.p12` n'est généré. Le mTLS de la branche exigences-completes utilise `deploy/nginx/gen-mtls-certs.sh` (fichiers `.crt` et `.key`, essais avec `curl`), pas le certificat `atm-demo-01` ; l'import dans un navigateur n'est pas fourni |
| E3-13 | divers | Type d'événement `withdrawal_withdrawal` ; `actor_id` vide pour les événements du DAB ; messages « Unknown ATM device » et « Invalid ATM signature » distincts, ce qui permet d'énumérer les DAB. | MINEUR | FACILE | À RENVOYER à l'étudiant 3 | ✅ corrigé par l'étudiant 4 (G9, `fix(securite): 503 on missing keys…`) ; `actor_id` des événements du DAB ⏳ |
| E3-14 | `security/tests/` | Les noms de fichiers diffèrent de §5.3 (`test_jwt.py` au lieu de `test_authentication.py`, etc.), mais l'écart est documenté dans le README. | MINEUR | — | Aucune action | ✅ aucune action requise |

### Points de mon périmètre relevés pendant l'audit

| # | Problème | Gravité | Effort | Décision | Statut |
|---|---|---|---|---|---|
| E4-1 | `.env.example` (à la racine, qui fait partie de mes livrables) ne contient ni `SEED_ATM_ID` (utilisé par `backend/seed.py:28`), ni les variables du signeur et de nginx. | MINEUR | FACILE | JE PEUX CORRIGER MOI-MÊME | ✅ corrigé par l'étudiant 4 (G12, `fix(securite): document ATM canonical strings…`) ; variables du signeur et de nginx ✅ ajoutées en phase 2 (lot 4, `.env.example`) |
| E4-2 | `frontend/`, `deploy/`, `docker-compose.yml`, `tests/integration/`, `docs/demo.md`, `docs/rapport/04_integration_limites/` et `docs/presentation/` n'existent pas encore. | — | — | Phase 2 | ✅ `frontend/`, `deploy/`, `docker-compose.yml`, `tests/integration/` et `docs/demo.md` créés en phase 2 ; ⏳ `docs/rapport/04_integration_limites/` et `docs/presentation/` restent à faire |

---

## 5. Transmission aux étudiants

Chaque constat porte sa décision (« À RENVOYER à l'étudiant N », « corrigé par l'étudiant 4 »).
Les constats ont été transmis aux étudiants 1, 2 et 3 ; les corrections faites par l'étudiant 4
restent **à valider** par l'étudiant propriétaire du code.

---

## 6. Récapitulatif par étudiant

Compteurs recalculés à partir des statuts actuels des sections 1 à 4 et de « Découvertes phase 2 » (branche exigences-completes ; les tests sont ceux relancés pour cette mise à jour : 82 + 213 + 75 = 370 réussis, 2 ignorés).
« Traités » regroupe les points corrigés ou documentés par l'étudiant 4, à valider.

| Étudiant | Tests actuels | Constats | Traités | Partiels | Ouverts | Découvertes phase 2 |
|---|---|---|---|---|---|---|
| 1 : biométrie | 82 réussis | 13 (E1-1 à E1-13) | 8 (E1-2 en option, E1-4, E1-5, E1-6, E1-7, E1-10, E1-11, E1-13 ; E1-13 sans la normalisation) | 1 (E1-1 : descripteur non réversible, mais pas de modèle appris) | 4 (E1-3, E1-8, E1-9, E1-12) | P2-005 traité (isolation des clés obsolètes, baaed79) |
| 2 : backend | 213 réussis, 2 ignorés (PostgreSQL) | 17 (E2-1 à E2-17) | 13 (E2-1 à E2-9, E2-11, E2-12, E2-16, E2-17) | 1 (E2-15 : suppression de client ajoutée, CNIE révoquée et `model_version` restent) | 3 (E2-10, E2-13, E2-14) | ouverts : P2-001, 002, 003 ; partiel : P2-007 ; traités : P2-008, 009, 011 |
| 3 : sécurité | 75 réussis | 14 (E3-1 à E3-14) | 12 (E3-1, 2, 3, 4, 5, 6, 7, 8, 9, 10, 11, 13 ; E3-6 et E3-13 en partie, E3-1 avec une PKI de test) | 0 | 1 (E3-12 : pas de `.p12`) ; E3-14 sans action | ouverts : P2-004, 006 ; traité : P2-013 |
| 4 : intégration | signer 13, portail 164, DAB 225 ; e2e Playwright 8 (hors CI) | 2 (E4-1, E4-2) | 1 (E4-1) | 1 (E4-2 : rapport et présentation à faire) | 0 | ouvert : P2-012 ; traité : P2-014 ; clos : P2-010 |

---

## 7. Conclusion (fin de phase 2, mise à jour de la branche exigences-completes)

**État** : les sept lots techniques sont livrés (signer, portail agence, DAB simulé, nginx TLS,
Docker Compose, tests d'intégration, `docs/demo.md`). Les trois blocages de l'audit initial sont levés :
- **B1 (CORS)** : contourné par l'architecture même origine (nginx) ;
- **B2 (`account_id` / `template_id`)** : traité (G1), à valider par l'étudiant 2 ;
- **B3 (authentification du DAB)** : signer livré ; la branche exigences-completes ajoute le corps
  dans `X-ATM-Signature` (E3-5), un listener mTLS de test (`127.0.0.1:8444`) et le TLS vérifié entre
  les services (S-052, R-101).

**Ajouts de la branche exigences-completes** :
- `GET /admin/status` (permission `VIEW_CONFIG`, rôle `admin`, R-095) : état technique en lecture seule ;
- nonces du DAB et compteurs de limitation persistants (migration `0005`, tables `used_nonces` et
  `rate_limit_counters`, clés stockées sous forme d'empreinte HMAC) : un rejeu ou un verrouillage
  survit à un redémarrage ;
- `POST /identify` (S-039, R-081) : désactivée par défaut, superviseur seulement ;
- listener mTLS nginx (R-023, R-134) et TLS interne (S-052, R-101) ;
- `react-router-dom` 7.18.7 dans les deux frontends (P2-014) ;
- projet Playwright `e2e/` (R-161), captures `docs/captures/e2e_*.png` ;
- correction de `AtmSession` : les événements `input` et `change` rafraîchissent l'inactivité après le
  gestionnaire de l'`<input>` (rafraîchissement différé), sans lui faire relire une valeur remise à zéro.

**Tests** (relancés pour cette mise à jour) : pytest des étudiants 1 à 3 : **370 réussis, 2 ignorés**
(tests PostgreSQL sans base) ; signer : 13 ; portail : 164 ; DAB : 225. `deploy/compose-smoke.sh` :
102 réussis ; `deploy/nginx/test_routing.sh` : 292 réussis (derniers chiffres communiqués, pile
Docker non relancée pour cette mise à jour). **e2e Playwright : 8 tests**, pilotant le portail et le
DAB dans Chromium headless sur la pile Compose ; ils ne sont **pas exécutés par la CI** (pile
Docker requise). Un premier passage de l'ancien `test_routing.sh` avait donné un échec sur un
contrôle sensible au temps (« Retry-After: 2 » après une rafale).

**Limites restantes (déclarées, non corrigées)** :
- l'adresse cliente vue par le backend est celle de la **passerelle Docker** du réseau `edge` (par
  exemple 172.28.11.1), pas celle du poste ; pour les quatre routes DAB, c'est l'adresse du signer
  (P2-012). Les limiteurs par IP regroupent donc les postes ;
- biométrie **synthétique** : aucun modèle appris, aucun contrôle de vivacité, FAR/FRR/EER nuls sur le visage et la fusion, FAR 1,33 % pour l'empreinte, sur
  données synthétiques, aucune donnée réelle ;
- **PKI de test seulement** : AC locales, pas de révocation (ni CRL ni OCSP), pas de rotation, clés
  sur un volume lisible par root ; pas de PKI de production ;
- la sonde de santé de nginx utilise `wget --no-check-certificate` sur la boucle locale du conteneur
  (busybox ne vérifie pas une AC) ;
- **pas de mTLS interne** : les liens nginx, signer, backend et PostgreSQL sont en TLS vérifié mais sans
  certificat client ; le mTLS externe ne concerne que le listener 8444 ;
- la chaîne de requête du DAB n'est pas signée (refusée en amont) ;
- le conteneur nginx démarre son processus maître en root ;
- aucun parcours e2e n'est dans la CI ; le retrait avec TOTP, l'audit et l'expiration de session ne
  sont pas couverts côté navigateur.

**Reste ouvert côté biométrie** (non traité à ce stade de la branche) : R-036, R-037, R-039, R-040
(état de l'audit ; R-039 et R-040 traités ensuite au lot L2 : bruit aléatoire désormais refusé ; R-036, R-037, R-057 et S-050 traités
au lot L1 : voir les annotations ci-dessous), S-014 (évaluation sur données synthétiques).

**Défauts ouverts** : voir le tableau de la section 6. Aucun ne bloque la démonstration.
Aucune conformité à la loi 09-08 ni autorisation de la CNDP n'est revendiquée.

---

## 8. Suivi des corrections

Les points des étudiants 2 et 3 ont été corrigés par moi (étudiant 4) en douze groupes,
G1 à G12. Ils sont **à valider** par l'étudiant propriétaire du code. Le détail de chaque
groupe est dans **`docs/corrections_etudiants_2_3.md`** : fichiers, raisons, tests, commit
suggéré, ordre d'application des patches, tableau « Non corrigé », et ce que chaque
étudiant doit relire.

- **Statuts** : chaque point des sections 1 à 4 porte maintenant l'un de ces statuts :
  - « ✅ corrigé par l'étudiant 4 (Gn, commit) » ;
  - « ✅ contourné » ;
  - « ⏳ reste à faire » (« non touché » pour l'étudiant 1).
- **Tests** à la fin des corrections (G1 à G12) : **221 passed, 2 skipped** (contre 102 passed et
  1 skipped au moment de l'audit, suites biométrie + backend + sécurité réunies). PostgreSQL :
  2 passed. Parcours HTTP réel : OK. Après la branche exigences-completes : **370 passed, 2 skipped**.
- **OpenAPI** : 21 chemins, 23 opérations. Les nouvelles routes sont
  `GET /clients/{id}/transactions` (G1), `GET /auth/me` et `POST /auth/logout` (G10), puis, sur la
  branche exigences-completes, `GET /admin/status` et `POST /identify`.
- **Migrations ajoutées** : `0003_client_failed_verifications` (G5),
  `0004_revoked_tokens` (G10) et `0005_persistent_security_state` (nonces et compteurs persistants).
  `alembic upgrade head` est obligatoire.
- **Non corrigés notables** :
  - E3-12 (`.p12` pour un navigateur) non livré ; E3-5 et B3/E3-1 sont traités sur la branche
    exigences-completes (corps signé, listener mTLS de test), sans PKI de production ;
  - l'usage unique du jeton d'approbation ;
  - E2-10, E2-13, E2-14, et E2-15 en partie (voir la section « Écarts de conformité traités ») ;
  - `biometrics/` : E1-1 à E1-3, E1-8, E1-9, E1-12.

## Écarts de conformité traités après l'audit

Exigences des deux documents de référence (sujet et répartition) corrigées dans le code, puis
relancées. Le statut indique ce qui reste vrai après correction.

| Exigence | Correctif | Commit | Statut |
|---|---|---|---|
| S-042, R-078, R-085 (suppression d'un client) | `DELETE /clients/{id}` (superviseur) : gabarits, lien pseudonyme et secret TOTP supprimés ; identité civile anonymisée ; ligne conservée (statut `deleted`) pour l'intégrité du journal ; atomique, idempotent ; événement `client_deleted` sans donnée personnelle ; bouton avec confirmation dans le portail ; test d'intégration activé | b35ecb9, 1ba9daa, eb35cd1 | Conforme côté code ; la rectification de l'identité civile n'existe toujours pas ; aucune migration. R-078 : `DELETE /templates/{id}` reste une **révocation** (client `revoked`, compte suspendu, octets des gabarits vidés, lignes conservées) ; la suppression complète passe par `DELETE /clients/{id}` (voir `security/README.md`) |
| R-105 (limitation) | 3 échecs TOTP sur une session : session bloquée, 429 `fallback_required` avec `Retry-After`, client orienté vers l'agence (même fenêtre que 3 refus biométriques), événement `totp_session_locked` ; limite 5 par minute inchangée | 6badb33, 906743a | Partiel : la limite de connexion du personnel reste à 5 échecs (`LOGIN_MAX_ATTEMPTS`, fenêtre 300 s) alors que le DAB bloque à 3 ; écart documenté et justifié dans `security/README.md`, alignable par configuration sans changement de code |
| R-040 (qualité empreinte) | Tests du refus `FingerprintUnreadableError` (dégradé lisse sans crêtes) | e681407 | Traité au lot L2 : contrôle qualité fondé sur les crêtes (cohérence d'orientation, énergie de bande) ; bruit aléatoire et dégradés refusés (initialement : bruit accepté) |
| R-059 (tests visage et fusion) | Visage différent sous le seuil ; seuils exacts de `make_decision` | 8fce1da | Traité au lot L1 : `biometrics/tests/test_face_detection.py` (0 visage, 2 visages, 1 visage, sur photos publiques scikit-image) ; la détection est opt-in (`FACE_DETECTION=required`) |
| R-049 (pas d'appariement artificiel) | Avertissement en tête et à l'exécution de `real_dataset_demo.py`, note dans `biometrics/README.md` | 4d28c32 | Conforme : script conservé, signalé comme hors évaluation |
| S-064 (métriques) | Clés Olivetti/SOCOFing isolées sous `legacy_single_modality_olivetti_socofing`, non servies par `GET /metrics` | baaed79 | Partiel : les taux restent nuls sur données synthétiques (S-014) |
| R-095 (état technique pour l'administrateur) | `GET /admin/status` (permission `VIEW_CONFIG`, rôle `admin` seulement) : version, seuils, limites de débit, drapeaux ; lecture seule, sans secret ; test de dérive RBAC | branche exigences-completes | Conforme côté code ; aucune migration |
| E3-5 (corps du DAB non signé) | `X-ATM-Signature` couvre le SHA-256 du corps brut ; le signer calcule l'empreinte sur le tampon exact transmis ; vecteur commun Python / Node | branche exigences-completes | Conforme pour le corps ; la chaîne de requête reste non signée (refusée en amont) |
| Nonces et limiteurs persistants | `DbNonceStore` et `DbRateLimiter` (tables `used_nonces`, `rate_limit_counters`, migration `0005`), empreintes HMAC, nonce refusé si la base est indisponible | branche exigences-completes | Conforme ; fenêtre fixe, horloges des réplicas à synchroniser |
| S-039, R-081 (identification 1:N) | `POST /identify` désactivée par défaut, superviseur seulement, 5 requêtes par minute, jamais relayée côté DAB, meilleur candidat seulement, journal sans donnée personnelle | branche exigences-completes | Conforme sous drapeau ; analyse d'impact préalable requise avant activation ; biométrie synthétique |
| R-023, R-134 (mTLS des DAB) | Listener nginx 8443 (hôte `127.0.0.1:8444`), certificat client obligatoire, quatre routes DAB seulement ; certificats de test (`gen-mtls-certs.sh`) | branche exigences-completes | Partiel : PKI de test, sans révocation ni rotation ; le listener 443 reste sans certificat client |
| S-052, R-101 (TLS interne) | nginx, signer, backend et PostgreSQL en TLS vérifié (AC interne de test, `proxy_ssl_verify on`, `verify-full`) | branche exigences-completes | Partiel : pas de mTLS interne ; sonde de santé nginx en `--no-check-certificate` sur la boucle locale |
| R-161 (tests de bout en bout) | Projet Playwright `e2e/` : 8 tests sur la pile Compose, captures `docs/captures/e2e_*.png` | branche exigences-completes | Partiel : hors CI, retrait avec TOTP et expiration de session non couverts |
| P2-014 (react-router) | `react-router-dom` 7.18.7 dans les deux frontends ; tests portail 164 et DAB 225 relancés | branche exigences-completes | Conforme ; voir P2-014 |
| Saisie dans le DAB (`AtmSession`) | Les événements `input` et `change` rafraîchissent l'inactivité après le gestionnaire de l'`<input>` (mise à jour différée) | branche exigences-completes | Corrigé ; révélé par les tests e2e |
| R-036, R-037, R-039, R-040, R-057, S-014, S-050 (visage, empreinte, évaluation) | Non traités à ce stade de la branche | — | **Ouvert** à l'audit (R-039/R-040 traités au lot L2 ; R-036/R-037/R-057/S-050 traités au lot L1 : détection Haar opt-in, descripteur LBP+HOG non réversible `face-lbphog-v1`, ré-enrôlement obligatoire ; biométrie synthétique) |

## Découvertes phase 2

### P2-001 : CNIE, téléphone et e-mail renvoyés en clair par `GET /clients`
- Lot : 2a. Étudiant responsable : 2.
- Fichier : `backend/app/schemas/client.py`, `ClientOut` (l. 12-34).
- Attendu : minimisation des données personnelles renvoyées aux écrans du personnel.
- Observé : `cnie`, `phone` et `email` sont renvoyés en entier à l'agent et au superviseur.
- Reproduction : `GET /clients` avec un JWT agent (observé par le coder du lot 2a sur un serveur réel, base SQLite jetable).
- Impact : le portail masque la CNIE (3 derniers caractères) et n'affiche ni téléphone ni e-mail, mais les données restent visibles dans la réponse réseau.
- Sévérité : faible. Bloquant : non.
- Correction proposée : masquer la CNIE côté API ou ajouter une route de détail réservée.
- Décision : renvoyer à l'étudiant 2. Statut : ouvert.
- Mise à jour phase 2 : laissé ouvert : contrat (schéma de réponse), décision de l'étudiant 2.
- Mise à jour (branche exigences-completes) : **toujours ouvert, non corrigé** : `GET /clients` et `GET /clients/{id}` renvoient encore `cnie`, `phone` et `email` complets au personnel (agent et superviseur), sans masquage côté API (`ClientOut`, `backend/app/schemas/client.py:18-20`). Ce qui a changé : la suppression d'un client (`DELETE /clients/{id}`) anonymise ces champs, mais elle ne s'applique pas aux clients actifs. Mitigation prévue, non faite : masquer la CNIE côté API ou réserver les valeurs complètes à une route de détail.

### P2-002 : dates renvoyées sans fuseau horaire
- Lot : 2a. Étudiant responsable : 2.
- Fichiers : sérialisation `datetime` de `ClientOut`, `TransactionOut`, `AuditEventOut`.
- Attendu : horodatages ISO 8601 avec fuseau (comme `expires_at` de `/auth/me`, qui porte `Z`).
- Observé : `created_at` du type `2026-12-09T02:22:05.610185` (SQLite). Non vérifié sur PostgreSQL.
- Impact : un client en heure locale peut mal lire la date. Le portail les lit comme UTC.
- Sévérité : faible. Bloquant : non. Décision : renvoyer à l'étudiant 2. Statut : ouvert.
- Mise à jour phase 2 : laissé ouvert : contrat (format de date), décision de l'étudiant 2.

### P2-003 : le retrait alternatif n'a pas de champ « motif »
- Lot : 2a. Étudiant responsable : 2.
- Fichier : `backend/app/schemas/withdrawal.py`, `AlternativeIn` (l. 17-22).
- Attendu : la spécification du secours demande la saisie du motif.
- Observé : aucun champ de motif, il n'est ni transmis ni journalisé.
- Impact : le portail demande le motif mais ne peut pas l'envoyer, et l'écran le dit.
- Sévérité : faible. Bloquant : non. Décision : renvoyer à l'étudiant 2 (ajout d'un champ facultatif et journalisation). Statut : ouvert.
- Mise à jour phase 2 : laissé ouvert : contrat (nouveau champ), décision de l'étudiant 2.

### P2-004 : même code `authorization_failed` pour deux cas de 403 du secours
- Lot : 2a. Étudiant responsable : 3.
- Fichier : `backend/app/security_boundary.py` (l. 216-218 pour l'approbation liée à une autre opération, `require()` pour le refus de permission).
- Observé : refus de permission de l'agent et approbation liée à une autre opération renvoient le même code.
- Impact : le portail décide sur l'étape d'exécution, pas sur un code distinct. Un refus de permission est alors lu comme une approbation non correspondante.
- Sévérité : informative. Bloquant : non. Décision : renvoyer à l'étudiant 3 (deux codes distincts). Statut : ouvert.
- Mise à jour phase 2 : laissé ouvert : contrat (codes d'erreur), décision de l'étudiant 3.

### P2-005 : `metrics.json` mélange résultats réels et synthétiques
- Lot : 2a. Étudiant responsable : 1.
- Fichier : `biometrics/evaluation/results/metrics.json`.
- Observé : des blocs `face` et `fingerprint` hérités (FAR 0.36 et 0.996) à côté de `test_results` synthétique à 0.
- Impact : `/metrics` est ambigu pour un afficheur. Le portail n'affiche que `test_results` avec la mention « évaluation synthétique ». Lien avec E1-4 et E1-5.
- Sévérité : faible. Bloquant : non. Décision : renvoyer à l'étudiant 1. Statut : ouvert.
- Mise à jour phase 2 : `run_experiments.py` n'écrase plus `metrics.json` (a7887ca), les fichiers hérités sont marqués obsolètes (113b975) et les blocs `face` et `fingerprint` hérités sont isolés sous `legacy_single_modality_olivetti_socofing`, non servis par `GET /metrics` (baaed79), à valider par l'étudiant 1. Statut actuel : traité.

### P2-006 : un TOTP faux et un échec d'authentification du DAB ont le même code
- Lot : 2b. Étudiant responsable : 3.
- Fichiers : `backend/app/routers/auth.py` (`totp_verify`, `http_error(exc, authenticate=True)`), `security/authentication/atm_auth.py`.
- Attendu : codes distincts pour « code TOTP incorrect » et « DAB non authentifié ».
- Observé : `POST /auth/totp/verify` avec un faux code renvoie 401 `authentication_failed` ; une signature DAB invalide renvoie aussi 401 `authentication_failed`.
- Impact : le DAB décide d'après la route (texte « Code incorrect ou expiré » sur la saisie du code). Pas d'impact sécurité.
- Sévérité : faible. Bloquant : non. Correction proposée : un code `totp_invalid`. Décision : renvoyer à l'étudiant 3. Statut : ouvert (même famille que P2-004).
- Mise à jour phase 2 : laissé ouvert : contrat (code d'erreur), décision de l'étudiant 3.

### P2-007 : un client suspendu reçoit `client_not_found` sur `/auth/challenge`
- Lot : 2b. Étudiant responsable : 2.
- Fichier : `backend/app/services/withdrawal_service.py`, `create_challenge` (code `client_not_active` de `MESSAGE_CODES` jamais émis côté DAB).
- Observé : suspendu et inconnu donnent la même réponse (probablement voulu : pas d'énumération).
- Impact : le DAB ne peut pas distinguer les deux cas et affiche un texte unique, ce qui est le comportement souhaité.
- Sévérité : informative. Bloquant : non. Décision : renvoyer à l'étudiant 2 (confirmer l'intention, retirer le code mort ou le documenter). Statut : ouvert.
- Mise à jour phase 2 : comportement documenté dans `docs/api.md` (189190c), à valider par l'étudiant 2 ; code mort `client_not_active` laissé ouvert (décision de l'étudiant 2). Statut actuel : partiel.

### P2-008 : un rejeu idempotent renvoie la première transaction avant tout contrôle d'état
- Lot : 2b. Étudiant responsable : 2.
- Fichier : `backend/app/services/withdrawal_service.py`, `_authorize` (recherche par clé d'idempotence avant `require_active`).
- Observé : après suspension du compte, rejouer la même clé renvoie la transaction exécutée.
- Impact : cohérent avec l'idempotence (aucun nouveau débit). À connaître.
- Sévérité : informative. Bloquant : non. Décision : renvoyer à l'étudiant 2 (documenter). Statut : ouvert.
- Mise à jour phase 2 : comportement documenté dans `docs/api.md` (189190c), à valider par l'étudiant 2. Statut actuel : documenté.

### P2-009 : défi valable 120 s seulement
- Lot : 2b. Étudiant responsable : 2 (`CHALLENGE_TTL_SECONDS`).
- Impact : serré pour importer deux fichiers, saisir le TOTP et confirmer ; le serveur applique ce délai aussi à `/withdrawals/authorize`. Le DAB affiche un compte à rebours. Lien avec E2-9.
- Sévérité : faible. Bloquant : non. Correction proposée : rendre le délai configurable. Décision : renvoyer à l'étudiant 2. Statut : ouvert.
- Mise à jour phase 2 : corrigé par l'étudiant 4 (189190c) : `CHALLENGE_TTL_SECONDS` configurable (1 à 86400, défaut 120 inchangé), à valider par l'étudiant 2. Statut actuel : corrigé.

### P2-010 : le signer ne distingue pas un délai dépassé d'un backend indisponible
- Lot : 2b. Étudiant responsable : 4 (lot 1, `deploy/atm-signer/server.js`).
- Observé : les deux cas renvoient 502 `upstream_unavailable` ; seul le message diffère.
- Impact : nul sur la sécurité. Le DAB traite les deux comme « résultat incertain ».
- Sévérité : informative. Bloquant : non. Décision : conservé tel quel (comportement sûr). Statut : clos sans correction.

### P2-011 : `/docs`, `/redoc` et `/openapi.json` exposés par le backend
- Lot : 3. Étudiant responsable : 2.
- Fichier : `backend/app/main.py:10` (`FastAPI(...)` sans `docs_url=None`).
- Observé : `GET /docs` et `GET /openapi.json` répondent directement sur le backend.
- Impact : faible tant que le backend n'est pas publié ; nginx les masque (404). `scripts/smoke_test.py` dépend de `/openapi.json`.
- Sévérité : faible. Bloquant : non. Décision : renvoyer à l'étudiant 2 (désactivation configurable en production). Statut : atténué par nginx, ouvert.
- Mise à jour phase 2 : corrigé par l'étudiant 4 (189190c) : `ENABLE_API_DOCS=0` désactive ces routes (défaut : activées), à valider par l'étudiant 2. Si désactivé, adapter le healthcheck Compose et `scripts/smoke_test.py`. Statut actuel : corrigé.

### P2-012 : le signer ne propage pas l'IP du client aux routes DAB
- Lot : 3. Responsable : 4 (lot 1, `deploy/atm-signer/server.js`).
- Observé : pour les 4 routes DAB, le backend voit l'adresse du signer ; les limiteurs par IP de ces routes sont donc communs à tous les DAB.
- Impact : limite de débit par IP peu utile sur ces routes. Les limiteurs par compte, par défi et par client restent actifs.
- Sévérité : faible. Bloquant : non. Décision : conservé tel quel, documenté. Statut : ouvert (risque résiduel).
- Mise à jour branche exigences-completes : toujours vrai. De plus, derrière Docker, nginx voit l'adresse de la passerelle du réseau `edge` et non celle du poste : même pour les routes du personnel, `X-Forwarded-For` contient la passerelle, donc les limiteurs par IP regroupent les postes de l'hôte. Les compteurs par compte, par défi et par client restent la référence.

### P2-013 : `scripts/generate_test_certs.sh` n'est pas exécutable
- Lot : 3. Responsable : 3 (script d'origine).
- Observé : « Permission non accordée » à l'exécution directe. `deploy/nginx/gen-certs.sh` l'appelle avec `bash`.
- Sévérité : informative. Bloquant : non. Décision : renvoyer à l'étudiant 3 (`chmod +x`). Statut : contourné.
- Mise à jour phase 2 : corrigé par l'étudiant 4 (6205a41, `chmod +x`), à valider par l'étudiant 3. Le commentaire de `deploy/nginx/gen-certs.sh` a été mis à jour. Statut actuel : corrigé.

### P2-014 : `react-router` vulnérable dans les deux frontends (npm audit)
- Lot : 7 (dépendance des lots 2a/2b). Responsable : 4 (frontend).
- Observé : `npm audit --omit=dev` signale `react-router`/`react-router-dom` 6.x (avis d'open redirect, ReDoS dans matchPath, injection via deserializeErrors en SSR). Les avis SSR ne s'appliquent pas (rendu client seulement) ; le risque d'open redirect est limité car aucune redirection n'est construite à partir d'une entrée utilisateur (non audité exhaustivement). Aussi : esbuild (serveur de développement) et tinypool, en dépendances de développement. Le correctif exige react-router 7 (changement majeur).
- Sévérité : moyenne. Bloquant : non. Décision initiale : non corrigé, pas de mise à jour forcée (risque de casser les 382 tests vitest). Statut initial : ouvert.
- Mise à jour fin de phase 2 : `npm audit --omit=dev` relancé sur les deux frontends. La version installée, `react-router-dom` 6.30.6, est la dernière de la branche 6.x, et les quatre avis (GHSA-wrjc-x8rr-h8h6, GHSA-337j-9hxr-rhxg, GHSA-7m2v-44vx-v55w, GHSA-x8j4-g9rr-8j87) couvrent toute la branche 6.x : aucune mise à jour dans la même version majeure ne les corrige.
- Mise à jour branche exigences-completes : passage à `react-router-dom` **7.18.7** dans les deux frontends. Les tests vitest sont relancés et passent (portail 164, DAB 225, soit 389 contre 382 au moment de la décision initiale). Statut actuel : **traité (clos)**. Les dépendances de développement (esbuild du serveur de développement, tinypool) ne sont pas concernées par ce passage.
