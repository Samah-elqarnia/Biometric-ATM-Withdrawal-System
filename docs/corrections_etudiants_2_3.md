# Corrections apportées au code des étudiants 2 (backend) et 3 (sécurité)

Ce document recense les corrections faites après l'audit d'intégration (`AUDIT.md`), groupe par groupe.
Chaque correction est **minimale et additive** : aucun nom de route n'est changé, la réponse de `/verify`
reste `{verification_id, decision, totp_required}` (sans score), celle de l'enrôlement reste
`{status, message, client_id}` (+ `totp_uri`), et tout changement de schéma de base passe par une nouvelle
migration Alembic. Les commits sont laissés à l'appréciation des étudiants concernés : un message est
suggéré pour chacun. Chaque correction doit être relue et validée par l'étudiant propriétaire du code.

Commande de test commune (depuis la racine du dépôt) :

```bash
export PYTHONPATH=$PWD PYTHONDONTWRITEBYTECODE=1
python -m pytest -q -p no:cacheprovider biometrics/tests backend/app/tests security/tests
# PostgreSQL réel (base jetable) :
TEST_DATABASE_URL=postgresql+psycopg://atm:atm@localhost:55435/atm \
  python -m pytest -q -p no:cacheprovider backend/app/tests/test_postgres_concurrency.py
```

---

## G1. B2 (E2-2) et E2-8 : identifiants du compte et du gabarit dans la fiche client, historique paginé

- **Identifiants de l'audit** : B2 / E2-2 (bloquant), E2-8 (important).
- **Fichiers modifiés** :
  - `backend/app/schemas/client.py` : champs ajoutés à `ClientOut`, nouveau schéma `TransactionOut`, fonction `format_amount` ;
  - `backend/app/routers/clients.py` : requête avec jointures externes, pagination de `GET /clients`, nouvelle route `GET /clients/{id}/transactions` ;
  - `backend/app/tests/test_clients.py` (nouveau) : 8 tests ;
  - `docs/openapi.json` (régénéré) et `docs/api.md` (tableau des routes).
- **Ce qui a changé** :
  1. `GET /clients` et `GET /clients/{id}` renvoient en plus `account_id`, `account_number`, `account_status`,
     `balance`, `daily_limit`, `template_id` et `template_status`. Ces champs sont facultatifs et valent `null`
     si le client n'a ni compte ni gabarit. Les champs existants sont inchangés.
  2. Le lien client ↔ gabarit passe toujours par `subject_links` **côté serveur** (jointure SQL). Seules les
     colonnes `id` et `status` du gabarit sont lues : ni les octets des gabarits, ni les nonces, ni la version
     de clé, ni le pseudonyme `subject_id` ne quittent la base pour cette route.
  3. **Montants** : `balance`, `daily_limit` et `amount` sont sérialisés en **chaîne à exactement 2 décimales**
     (`"1500.00"`), via `format_amount`. C'est la forme JSON que Pydantic donne déjà aux `Decimal` (chaîne),
     mais avec un nombre de décimales fixe ; le type OpenAPI est `string`. Les montants des autres routes
     (`"1000"` vs `"1000.00"`, E2-11) ne sont pas modifiés dans ce groupe.
  4. Nouvelle route `GET /clients/{id}/transactions?limit=&offset=` (rôle agent ou superviseur, comme
     `GET /clients/{id}`) : `limit` par défaut 50, de 1 à 200 ; `offset` ≥ 0 ; réponse
     `[{id, amount, type, status, atm_id, created_at}]` triée du plus récent au plus ancien (`created_at`
     décroissant, puis `id` pour départager) ; 404 `Client not found` si le client est inconnu ; liste vide
     si le client n'a pas de compte ou pas d'opération. Ni `challenge_id` ni `idempotency_key` ne sont exposés.
  5. `GET /clients` accepte `limit` (1 à 200) et `offset` (≥ 0), tous deux facultatifs. **Sans paramètre, le
     comportement est inchangé** : tous les clients, du plus récent au plus ancien. Un départage par `id` a
     été ajouté au tri pour que la pagination soit stable quand deux clients ont la même date.
  6. Hors bornes → 422 (validation FastAPI standard).
- **Pourquoi** : les routes de cycle de vie (`/accounts/{account_id}/suspend|reactivate`,
  `PUT|DELETE /templates/{template_id}`) et les routes de secours (`/auth/approval`,
  `/withdrawals/alternative`) attendent l'identifiant du compte ou du gabarit, que le portail ne pouvait
  obtenir nulle part (seul `/auth/challenge`, côté DAB, renvoyait `account_id`). La section 6.1 demande aussi
  un solde et un « historique autorisé » sur la fiche client. Aucune migration n'est nécessaire.
- **Comment tester** :
  ```bash
  python -m pytest -q -p no:cacheprovider backend/app/tests/test_clients.py
  ```
  Les tests vérifient : présence et valeur des 7 champs ; que les identifiants renvoyés fonctionnent avec
  `/accounts/{id}/suspend` et `DELETE /templates/{id}` (et que les statuts reflètent l'action) ; qu'aucun
  octet de gabarit ni nonce (base64 ou hexadécimal), ni le `subject_id`, n'apparaît dans la réponse ;
  champs `null` sans compte ni gabarit ; 404 ; tri, limite par défaut, pagination et bornes (422) de
  l'historique ; isolation entre clients ; pagination facultative de `GET /clients` ; refus du rôle admin (403).
  Parcours réel sur PostgreSQL : après un retrait accepté, `GET /clients/{id}` renvoie `account_id`,
  `template_id` et `balance: "4000.00"`, et `GET /clients/{id}/transactions` renvoie la transaction de
  `"1000.00"`.
- **Commit suggéré** :
  ```
  fix(backend): expose account/template ids and paginated history on client file (B2, E2-8)
  ```
- **À valider par l'étudiant 2.**

---

## G2. E2-4 : solde initial fictif à l'enrôlement (`DEMO_INITIAL_BALANCE`)

- **Identifiant de l'audit** : E2-4 (important pour la démonstration).
- **Fichiers modifiés** :
  - `backend/app/config.py` : nouvelle fonction `demo_initial_balance()` ;
  - `backend/app/services/enrollment_service.py` : solde initial du compte créé = `demo_initial_balance()` ;
  - `backend/app/tests/test_enrollment.py` : 16 tests ajoutés (dont 14 cas paramétrés) ;
  - `.env.example` : variable ajoutée dans la section « Development only » ;
  - `backend/README.md` : paragraphe sur la variable et le seed.
- **Ce qui a changé** :
  1. Nouvelle variable d'environnement `DEMO_INITIAL_BALANCE`, **par défaut `0.00`** : sans elle, le
     comportement est exactement celui d'avant (solde 0 DH). Le plafond quotidien reste 2000 DH.
  2. Valeur acceptée : décimal fini, ≥ 0, **au plus 2 décimales**, tenant dans `NUMERIC(14,2)`
     (≤ 999999999999.99). Elle est normalisée à 2 décimales (`5000` → `5000.00`). Une valeur vide vaut `0.00`,
     et `-0` est normalisé en `0.00`.
  3. **Choix pour une valeur invalide** (`abc`, `-1`, `10.005`, `NaN`, `Infinity`, `1e13`…) :
     **refus de l'enrôlement en `500`** avec un message explicite :
     `{"detail": "Server misconfiguration: DEMO_INITIAL_BALANCE must be a decimal >= 0 with at most 2 decimals"}`.
     La variable est lue et validée **au tout début** de `enroll()`, avant tout calcul de gabarit ou toute
     écriture : rien n'est créé à moitié. Le refus est journalisé côté serveur
     (`logger.error`, module `enrollment_service`) **sans la valeur fournie**. La lecture se fait à chaque enrôlement (comme
     `ENABLE_EVALUATION_METRICS`) plutôt qu'au chargement du module, pour rester testable sans
     recharger l'application et pour ne pas empêcher le démarrage du reste de l'API (DAB, audit…) à cause
     d'un réglage de démonstration.
  4. Le seed (`backend/seed.py`) n'est pas modifié : il reste utile pour créer le DAB et le personnel, et
     il remet toujours les comptes `DEMO-*` à 5000 DH quand on le relance.
- **Pourquoi** : un client enrôlé depuis le portail avait 0 DH et aucune route ne permet de créditer un
  compte ; il fallait relancer le seed, qui remettait aussi à zéro les autres comptes de démonstration
  (retrait juste après l'enrôlement → `409 Insufficient balance`). Le solde reste **fictif** et réservé à la
  démonstration.
- **Comment tester** :
  ```bash
  python -m pytest -q -p no:cacheprovider backend/app/tests/test_enrollment.py
  ```
  Les tests vérifient : solde `"0.00"` par défaut ; `"5000.00"` avec `DEMO_INITIAL_BALANCE=5000` (plafond
  toujours `"2000.00"`) ; refus en 500 pour 7 valeurs invalides sans créer de client, avec une ligne de
  journal qui ne contient pas la valeur ; normalisation de valeurs valides (`""`, `0`, `-0`, `-0.00`, `12.5`,
  maximum de `NUMERIC(14,2)`).
  Parcours réel sur PostgreSQL avec `DEMO_INITIAL_BALANCE=5000.00` et **sans relancer le seed** entre
  l'enrôlement et le retrait : retrait de 1000 DH `accepted`, solde ensuite `"4000.00"`. Contre-épreuve sans
  la variable : `409 Insufficient balance`, comme avant. `docs/openapi.json` est inchangé (vérifié).
- **Commit suggéré** :
  ```
  fix(backend): configurable fictional opening balance at enrollment (E2-4, DEMO_INITIAL_BALANCE)
  ```
- **À valider par l'étudiant 2.**

---

## G3. E2-5 : un format d'erreur unique

- **Identifiant de l'audit** : E2-5 (important).
- **Fichiers modifiés** :
  - `backend/app/errors.py` (nouveau) : gestionnaires d'exceptions globaux, table message → code,
    ajustement du schéma OpenAPI des 422 ;
  - `backend/app/main.py` : appel à `install_error_handlers(app)` ;
  - `backend/app/services/enrollment_service.py` : le 500 `DEMO_INITIAL_BALANCE` (G2) porte désormais
    directement le code `server_misconfigured` (son message contient la cause, donc il ne pouvait pas
    figurer dans la table) ;
  - `backend/app/tests/test_enrollment.py` : test G2 adapté (`detail.code` / `detail.message`) ;
  - `backend/app/tests/test_errors.py` (nouveau) : 8 tests ;
  - `docs/api.md` : section « Format des erreurs » avec la liste des codes ;
  - `docs/openapi.json` (régénéré : seuls `HTTPValidationError` et `ValidationError` changent).
- **Ce qui a changé** : toutes les erreurs ont la forme `{"detail": {"code": "...", "message": "..."}}`.
  1. `HTTPException` avec un `detail` texte : le message est **gardé tel quel** et un `code` stable est
     ajouté via la table `MESSAGE_CODES` (33 messages du backend, plus `Not Found` et `Method Not Allowed`
     de Starlette), avec un repli par statut (`not_found`, `conflict`, `forbidden`,
     `payload_too_large`…, sinon `http_<statut>`). Statut et en-têtes (`WWW-Authenticate`, `Allow`,
     `Retry-After`) conservés.
  2. `HTTPException` dont le `detail` est déjà `{code, message}` (sécurité, biométrie, `totp_required`) :
     inchangée.
  3. Validation (422) : `{"detail": {"code": "validation_error", "message": "Invalid request",
     "errors": [{loc, msg, type}]}}`. Les champs `input` (valeur soumise) et `ctx` de Pydantic sont
     supprimés : la requête n'est plus renvoyée en écho.
  4. 404 (route inconnue) et 405 (mauvaise méthode, en-tête `Allow` gardé) de Starlette suivent la même
     forme. Une exception inattendue donne `500 {"code": "internal_error", "message": "Internal server
     error"}` sans aucun détail interne (la trace reste dans les journaux du serveur).
  5. Aucune réponse de succès ne change (dont `/verify` et l'enrôlement), aucun statut HTTP ne change, aucun
     message ne change.
  6. OpenAPI : la génération reste automatique, mais `install_error_handlers` enveloppe `app.openapi` pour
     que `HTTPValidationError` décrive la forme réelle des 422 (`detail` objet `{code, message, errors}`)
     et que `ValidationError` ne liste plus `input` ni `ctx`. `docs/openapi.json` est régénéré : seuls ces
     deux schémas changent (aucune route, aucune réponse de succès).
  7. Codes en MAJUSCULES (`INVALID_IMAGE`, `TEMPLATE_INTEGRITY`, `SECRET_INTEGRITY`…) : ils viennent du
     module biométrique ou du chiffrement et ne sont pas renommés ; c'est signalé dans `docs/api.md`.
- **Pourquoi** : trois formes d'erreur coexistaient (`{"detail": "texte"}`, `{"detail": {code, message}}`
  et la liste Pydantic), ce qui obligeait le frontend à toutes les gérer et à comparer des textes anglais.
  La liste Pydantic renvoyait aussi la valeur soumise (`input`).
- **Comment tester** :
  ```bash
  python -m pytest -q -p no:cacheprovider backend/app/tests/test_errors.py
  ```
  Les tests vérifient : code dérivé et message conservé (409 `cnie_already_enrolled`, 404
  `client_not_found`) ; forme structurée inchangée et `WWW-Authenticate` conservé (401) ; 422 sans
  `input` ni valeur soumise, en query et en JSON ; 404 de route inconnue et 405 avec `Allow` ;
  `Retry-After` conservé, repli par statut pour un message inconnu, 500 sans détail interne (petite
  application de test) ; **analyse `ast` de tous les appels `HTTPException(...)` du backend** (detail
  positionnel ou `detail=`) : un texte littéral doit être dans la table, sinon le detail doit être un
  `{code, message}` littéral ou `exc.as_detail()` ; une f-string ou une variable fait échouer le test
  avec le fichier et la ligne (un test vérifie que l'analyse les détecte) ; le schéma OpenAPI des 422
  décrit la forme réelle.
  Vérifié aussi avec curl sur le serveur réel : 409 CNIE en double, 401 sans jeton (avec
  `WWW-Authenticate: Bearer`), 422 (query et corps JSON), 404 route inconnue, 404 client inconnu, 405
  avec `Allow: GET`.
- **Commit suggéré** :
  ```
  fix(backend): single {code, message} error format for every API error (E2-5)
  ```
- **À valider par l'étudiant 2** (et information à l'étudiant 3 : ses codes `{code, message}` sont
  repris tels quels ; à l'étudiant 4 : `api.js` peut ne plus gérer qu'une forme).

---

## G4. E2-6 : retraits refusés journalisés ; E2-7 : pseudonyme et client_id jamais dans le même événement

- **Identifiants de l'audit** : E2-6 et E2-7 (importants).
- **Fichiers modifiés** :
  - `backend/app/services/withdrawal_service.py` : nouvelle fonction `record_refusal` ; `authorize`
    devient une enveloppe de `_authorize` (corps inchangé) qui journalise tout refus ; les événements
    `challenge_blocked`, `verification_rejected` et `verification_accepted` prennent le client_id ;
  - `backend/app/services/fallback_service.py` : même enveloppe pour `alternative` (`_alternative`) ;
  - `backend/app/services/enrollment_service.py` : `enrollment_created` sans pseudonyme ;
  - `backend/app/services/lifecycle_service.py` : `template_updated` et `template_revoked` prennent le client_id ;
  - `backend/app/tests/test_audit_events.py` (nouveau) : 5 tests ;
  - `backend/app/tests/test_postgres_concurrency.py` : 1 test PostgreSQL ajouté (le test existant n'est pas modifié) ;
  - `docs/api.md` : section « Journal d'audit ».
- **Ce qui a changé (E2-6)** :
  1. Tout `HTTPException` levé pendant `/withdrawals/authorize` ou `/withdrawals/alternative` produit un
     événement `withdrawal_refused` : solde insuffisant, plafond, profil ou compte inactif, liaison
     incorrecte, `totp_required`, défi ou session déjà utilisé ou expiré, clé d'idempotence réutilisée,
     compte inconnu, contrôle CNIE ou approbation manquant, transaction déjà exécutée. La réponse HTTP ne
     change pas.
  2. `detail = "<withdrawal|alternative>:<code>:<référence>"`. Le code est celui du format d'erreur du G3
     (`normalize_detail`). La référence est l'identifiant du défi (DAB) ou la clé d'idempotence (secours),
     tronquée à 100 caractères. Pas de montant, pas de score.
  3. `subject_id` = propriétaire du compte **relu en base** (`accounts.client_id`), et non le `client_id`
     envoyé par la requête ; `null` si le compte n'existe pas. `actor_id` = identifiant du DAB, ou de l'agent
     pour le secours.
  4. **Transactions** : `record_refusal` fait d'abord `db.rollback()` : aucun débit, le défi et la session
     restent dans leur état, et le verrou de ligne du compte est relâché. Il écrit ensuite l'événement avec
     `record()`, le seul chemin d'écriture : même chaîne HMAC, même `LOCK TABLE audit_events IN EXCLUSIVE
     MODE` sous PostgreSQL. Puis il valide cette transaction séparée. La transaction de refus ne tient que
     le verrou d'audit : il n'y a pas d'ordre de verrous inversé avec un débit concurrent (compte puis
     audit), donc pas d'interblocage.
     Si l'écriture d'audit échoue elle-même (clé absente, erreur de base…), elle est annulée et tracée
     côté serveur (`logger.exception`), puis c'est **la `HTTPException` d'origine** qui est relevée : le
     client reçoit toujours le vrai motif du refus, jamais une erreur d'audit.
  5. Non journalisés dans ce groupe, comme demandé :
     - les échecs d'authentification du DAB et de signature de transaction (étudiant 3) ;
     - le 403 « Separate agent and supervisor roles required » levé dans le routeur avant le service ;
     - l'approbation superviseur invalide (`require_matching_approval`, étudiant 3).
- **Ce qui a changé (E2-7)** : convention unique : **`subject_id` = identifiant du client** pour tout
  événement qui concerne un client. Le pseudonyme `biometric_templates.subject_id` n'est plus jamais
  écrit dans le journal.
  - Connexions du personnel (inchangées) : `staff_login` met l'utilisateur dans `actor_id`
    et laisse `subject_id` vide ; `staff_login_failed` met l'utilisateur (s'il existe) dans
    `subject_id` ; `staff_login_blocked` n'a pas de sujet.
  - `enrollment_created` n'a plus de `detail` (avant : pseudonyme + client_id).
  - Les événements de vérification et de gabarit utilisaient le pseudonyme : ils utilisent maintenant le
    client_id, déjà connu du service ; il n'a pas fallu l'aller chercher.
  - Tous les appels à `record()` ont été vérifiés (grep) : aucun ne mélange les deux.
- **Limite** : les événements **déjà écrits** dans une base existante ne sont pas réécrits. Le journal est
  en ajout seul et chaîné par HMAC : les modifier casserait la chaîne. Les anciens `enrollment_created`
  d'une base de démonstration gardent donc le lien ; il faut recréer la base de démonstration pour partir
  d'un journal propre.
- **Pourquoi** : §1.3 (étape 8) et §5.2 exigent que les refus soient journalisés. Le lien pseudonyme ↔
  identité dans le journal annulait l'intérêt de `subject_links`.
- **Comment tester** :
  ```bash
  python -m pytest -q -p no:cacheprovider backend/app/tests/test_audit_events.py
  TEST_DATABASE_URL=postgresql+psycopg://atm:atm@localhost:55435/atm \
    python -m pytest -q -p no:cacheprovider backend/app/tests/test_postgres_concurrency.py
  ```
  - **SQLite** : pour chacun des 7 refus du DAB, la réponse, le `detail` exact, le sujet et l'acteur sont
    vérifiés, ainsi que l'absence de débit et le défi resté à `verified` ; la chaîne reste valide
    (`verify_stored_chain`).
  - **Secours** : 2 refus vérifiés, puis le retrait réussit.
  - **Compte inconnu** : l'événement a un `subject_id` à `null`.
  - **Audit en panne** (`record` qui lève `SecurityConfigurationError`) : le DAB reçoit toujours
    `insufficient_balance` et le secours `supervisor_approval_required` ; aucun événement, aucun débit, et
    une trace dans les journaux du serveur.
  - **Parcours complet** (enrôlement, rejet, acceptation, retrait, mise à jour et révocation du gabarit) :
    aucun événement ne contient le pseudonyme.
  - **PostgreSQL** : 4 retraits concurrents de 100 DH sur un solde de 100 DH donnent 1 acceptation et
    3 refus `insufficient_balance` journalisés, des séquences 1..n contiguës et une chaîne valide. Le test
    a été lancé 5 fois de suite sans échec.
  - **Parcours réel** (curl) : refus pour solde insuffisant (solde forcé à 50 DH par psql pour l'essai) et
    pour plafond dépassé. Les deux `withdrawal_refused` apparaissent dans `/audit/events` (admin), et
    `/audit/integrity` renvoie `valid: true`. 0 événement contient le pseudonyme du client.
- **Commit suggéré** :
  ```
  fix(backend): audit refused withdrawals and keep pseudonym out of audit events (E2-6, E2-7)
  ```
- **À valider par l'étudiant 2**, et par **l'étudiant 3** pour le journal : convention `subject_id` et
  écriture après annulation.
