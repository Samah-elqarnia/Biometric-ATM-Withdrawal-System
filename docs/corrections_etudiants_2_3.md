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

## Sommaire

| Groupe | Audit | Titre | Commit suggéré | À valider par |
|---|---|---|---|---|
| G1 | B2 / E2-2, E2-8 | Identifiants du compte et du gabarit, historique paginé | `fix(backend): expose account/template ids and paginated history on client file (B2, E2-8)` (**déjà commité : `60a952b`**) | Étudiant 2 |
| G2 | E2-4 | Solde initial fictif (`DEMO_INITIAL_BALANCE`) | `fix(backend): configurable fictional opening balance at enrollment (E2-4, DEMO_INITIAL_BALANCE)` | Étudiant 2 |
| G3 | E2-5 | Format d'erreur unique `{code, message}` | `fix(backend): single {code, message} error format for every API error (E2-5)` | Étudiant 2 (information à l'étudiant 3) |
| G4 | E2-6, E2-7 | Retraits refusés journalisés ; pseudonyme hors du journal | `fix(backend): audit refused withdrawals and keep pseudonym out of audit events (E2-6, E2-7)` | Étudiants 2 et 3 |
| G5 | E2-3 (+ E3-4) | 3 échecs biométriques par client, puis secours | `fix(backend): limit biometric failures per client and direct to branch fallback (E2-3)` | Étudiants 2 et 3 |
| G6 | E2-11, E2-12, E2-16, E2-1 | Montants à 2 décimales, CORS facultatif, documentation | `fix(backend): 2-decimal amounts, optional CORS without ATM headers, doc fixes (E2-11, E2-12, E2-16, E2-1)` | Étudiant 2 (et 4) |
| G7 | E3-3 | Seuls les échecs comptent dans le quota par IP, `Retry-After` | `fix(securite): count only failed logins in the IP rate limiter and send Retry-After (E3-3)` | Étudiant 3 |
| G8 | E3-2 | Rôle auditeur et routes branchées sur la matrice | `fix(securite): add auditor role and wire routes to the permission matrix (E3-2)` | Étudiant 3 |
| G9 | E3-7, E3-8, E3-13 | 503 sans clés, QR TOTP sans CNIE, erreurs DAB uniformes, nom d'événement | `fix(securite): 503 on missing keys, TOTP label without CNIE, uniform ATM auth errors, event naming (E3-7, E3-8, E3-13)` | Étudiant 3 |
| G10 | E3-6 | `/auth/logout` avec révocation, `/auth/me` | `fix(securite): add /auth/logout with token revocation and /auth/me (E3-6)` | Étudiant 3 |
| G11 | E3-5 | Signature du corps des requêtes DAB | **non corrigé** (aucun commit) | Étudiant 3 (+ étudiant 4) |
| G12 | E3-11, E3-10, E4-1 | Textes signés documentés, `SECURITY_HMAC_KEY` réservée, `.env.example`, rapport 03 | `fix(securite): document ATM canonical strings and reserved SECURITY_HMAC_KEY (E3-11, E3-10)` | Étudiant 3 |
| — | — | Consolidation de ce document et de `AUDIT.md` | `docs: consolidate student 2/3 corrections and update audit status` | Étudiant 4 |

## Ordre d'application des patches

Les patches sont des différences entre instantanés successifs du dépôt (`snap/G(n-1)` →
`snap/Gn`). Ils s'appliquent **dans l'ordre**, un commit par groupe, à partir du commit
`60a952b` (G1, déjà fait), sur un arbre propre, depuis la racine du dépôt :

```bash
git apply --index G2.patch   && git commit -m "fix(backend): configurable fictional opening balance at enrollment (E2-4, DEMO_INITIAL_BALANCE)"
git apply --index G3.patch   && git commit -m "fix(backend): single {code, message} error format for every API error (E2-5)"
# ... G4 à G10, puis G12a_doc.patch, chacun avec son message (sommaire ci-dessus)
git apply G12b_consolidation.patch   # AUDIT.md n'est pas suivi par Git : pas de --index
git add docs/corrections_etudiants_2_3.md AUDIT.md && git commit -m "docs: consolidate student 2/3 corrections and update audit status"
```

- Chaque patch contient la mise à jour de ce document pour son groupe.
- La séquence G2 → G10 a été rejouée avec `git apply --index` sur une copie jetable de
  `60a952b` : le résultat est identique à l'arbre final.
- Après G5 et après G10, il faut lancer `alembic upgrade head` (migrations 0003 et 0004).

Nombre de tests à la fin de chaque groupe (suite complète biométrie + backend + sécurité,
SQLite ; relancée sur chaque instantané) :

| Avant | G1 | G2 | G3 | G4 | G5 | G6 | G7 | G8 | G9 | G10 | G11 | G12 |
|---|---|---|---|---|---|---|---|---|---|---|---|---|
| 102 (+1 ignoré) | 110 | 126 | 134 | 139 (+2) | 161 | 171 | 185 | 194 | 210 | 217 | — | 221 (+2 ignorés) |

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
     `{"detail": "Server misconfiguration: DEMO_INITIAL_BALANCE must be a decimal >= 0 with at most 2 decimals"}`
     (forme finale depuis G3 : `{"detail":{"code":"server_misconfigured","message":…}}`).
     **Depuis la retouche G9**, le message est générique, `"Server misconfiguration"`, et le
     nom de la variable n'est plus que dans le journal du serveur.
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

---

## G5. E2-3 (et E3-4) : au plus 3 échecs biométriques PAR CLIENT, puis orientation vers le secours

- **Identifiants de l'audit** : E2-3 (important), lié à E3-4 (étudiant 3).
- **Fichiers modifiés** :
  - `backend/alembic/versions/0003_client_failed_verifications.py` (nouveau) : migration `0003_client_failures` ;
  - `backend/app/models/client.py` : colonnes `failed_verifications` et `last_failed_at` ;
  - `backend/app/config.py` : `client_max_failed_verifications()` et `client_failed_window_seconds()` ;
  - `backend/app/services/withdrawal_service.py` : contrôle dans `create_challenge` et `verify_challenge`,
    comptage des échecs, journalisation ;
  - `backend/app/services/lifecycle_service.py` : la réactivation remet le compteur à zéro ;
  - `backend/app/tests/test_client_attempts.py` (nouveau) : 22 tests (dont cas paramétrés) ;
  - `backend/app/tests/test_verification.py` : deux tests existants **réordonnés**, sans changer leurs
    assertions (voir plus bas) ;
  - `.env.example`, `backend/README.md`, `docs/api.md`.
- **Ce qui a changé** :
  1. **Configuration** :
     - `CLIENT_MAX_FAILED_VERIFICATIONS` : 3 par défaut ;
     - `CLIENT_FAILED_WINDOW_SECONDS` : 900 par défaut.

     Elles sont relues à chaque appel, comme `DEMO_INITIAL_BALANCE`. Chacune doit être un entier ≥ 1 ;
     sinon `/auth/challenge` et `/verify` répondent `500 server_misconfigured`, avec une ligne de journal
     côté serveur qui ne contient pas la valeur. Depuis la retouche G9, le message de la réponse
     est générique (`"Server misconfiguration"`) ; le journal nomme la variable.
  2. **Comptage** : chaque échec biométrique du client compte, quel que soit le défi. Un refus de
     décision compte, une erreur de **capture** aussi (`INVALID_IMAGE`, `LOW_IMAGE_QUALITY`,
     `FACE_NOT_DETECTED`, `FINGERPRINT_UNREADABLE` ; les 413 et images vides sont refusés avant).
     Une erreur **côté serveur** (`TEMPLATE_INTEGRITY`, `SECRET_INTEGRITY`, `MODEL_ERROR`,
     `INVALID_TEMPLATE`, erreurs de sécurité, tout 5xx) ne compte **pas** contre le client : liste
     blanche `CLIENT_CAPTURE_ERRORS`. Elle compte toujours pour la limite par défi, comme avant.
     - Les échecs comptés sont ceux depuis le **dernier succès** : un succès remet le compteur à zéro.
     - La fenêtre glisse à partir du **dernier échec** : si le dernier échec date de plus de
       `CLIENT_FAILED_WINDOW_SECONDS`, le compteur repart de zéro. Le blocage se lève donc tout seul
       900 s après le dernier échec.
     - Une réactivation du compte par un superviseur (`/accounts/{id}/reactivate`) remet aussi le
       compteur à zéro.
  3. **Seuil atteint** (3e échec) : le défi en cours passe à `blocked`, puis :
     - `/auth/challenge` répond
       `429 {"detail":{"code":"fallback_required","message":"Too many failed attempts: please visit a branch"}}`
       avec l'en-tête `Retry-After` (secondes restantes) ;
     - `/verify` sur un défi **déjà émis** et encore ouvert répond pareil, et ce défi passe à `blocked`.
       Sans cela, un défi obtenu avant le blocage aurait encore permis des essais.
     - Le message est neutre : il ne donne ni nombre d'essais ni score.
  4. **`/verify` inchangé** : la réponse de succès reste `{verification_id, decision, totp_required}`. Pas
     de champ `attempts_remaining`, pas de score.
  5. **Secours** : `/withdrawals/alternative` ne consulte pas ce compteur. Le secours en agence reste
     possible pour un client bloqué : c'est l'orientation voulue.
  6. **Journal** (convention du G4 : `subject_id` = client_id, pas de pseudonyme, pas de score) :
     - `challenge_blocked` (detail = défi) est désormais écrit **aussi** dans la branche du refus
       biométrique ; avant, il ne l'était que pour une image refusée ;
     - `client_blocked` (detail = défi) quand le seuil est atteint ;
     - `challenge_refused_fallback_required` (actor = DAB) quand `/auth/challenge` refuse un client bloqué ;
     - `verification_refused_fallback_required` (detail = défi) dans le cas de `/verify` décrit au point 3.
  7. La limite de 3 essais **par défi** est conservée telle quelle.
- **Choix du stockage : migration 0003** (colonnes sur `clients`), plutôt qu'un calcul à partir des
  `auth_challenges` ou du journal :
  - `/verify` verrouille la ligne du client (`SELECT … FOR UPDATE`) avant de compter. Deux vérifications
    simultanées sur deux défis du même client sont donc sérialisées et ne peuvent pas dépasser la limite.
    Un comptage dérivé n'aurait pas de ligne unique à verrouiller.
  - `auth_challenges.attempts` compte aussi les succès et ne date pas chaque échec. Le journal, lui, ne
    trace pas les échecs d'image comme des refus, et dépendre de son contenu pour une décision de
    sécurité le couplerait à la convention d'audit.
  - Verrous : `/verify` verrouille le défi, puis le client, puis l'audit ; `/accounts/{id}/reactivate`
    écrit le client puis le compte ; `/withdrawals/authorize` ne verrouille jamais le client. Il n'y a
    donc pas de cycle de verrous.
  - 0001 et 0002 ne sont pas modifiées. La migration est réversible : `downgrade` supprime les deux
    colonnes.
- **Tests existants mis à jour** (changement voulu) : deux tests faisaient 3 refus puis demandaient un
  nouveau défi, ce que la nouvelle règle refuse justement.
  - `test_both_modalities_required_and_scores_private` : le cas accepté passe avant les 3 refus.
  - `test_three_failed_attempts_and_expiration` : le défi « expiré » est émis avant les 3 refus.

  Les assertions sont identiques. La limite par défi (3 refus, puis 409) est toujours testée.
- **Pourquoi** : la limite ne s'appliquait qu'à chaque défi. Après 3 refus et un 409, un nouveau défi
  rendait 3 essais, sans fin : l'audit a mesuré 6 échecs sans blocage. Rien ne permettait non plus au DAB
  d'orienter le client vers le secours (§7, « échecs répétés »).
- **Comment tester** :
  ```bash
  python -m pytest -q -p no:cacheprovider backend/app/tests/test_client_attempts.py backend/app/tests/test_verification.py
  alembic -c backend/alembic.ini upgrade head && alembic -c backend/alembic.ini downgrade -1 \
    && alembic -c backend/alembic.ini upgrade head
  ```
  - **Blocage** : 3 refus répartis sur 1, 2 ou 3 défis donnent ensuite un 429 `fallback_required` avec
    `Retry-After`, le dernier défi `blocked` et les événements attendus.
  - **Défi déjà émis** : il est refusé en 429 une fois le client bloqué.
  - **Succès intermédiaire** : il remet le compteur à zéro, et la forme de `/verify` est inchangée.
  - **Fenêtre** : simulée en reculant `last_failed_at`, elle lève le blocage, et les anciens échecs ne
    comptent plus.
  - **Configuration** : seuil 1 et fenêtre 60 s, vérifiés ; valeurs invalides (`0`, `-1`, `abc`, `1.5`)
    → 500 `server_misconfigured` sur `/auth/challenge` et `/verify`, journal sans la valeur.
  - **Erreurs serveur** (`TEMPLATE_INTEGRITY`, `SECRET_INTEGRITY`, `MODEL_ERROR`, 503) : compteur client à
    0, défi bloqué après 3 essais, nouveau défi accepté. **Erreurs de capture** (`INVALID_IMAGE` ×3) : 429.
  - **Isolation** : un client A bloqué ne bloque pas un client B.
  - **Secours et réactivation** : le secours est accepté pendant le blocage, puis la réactivation
    débloque le client.
  - **Chaîne d'audit** : valide dans tous les cas.
  - **Migration** : sur PostgreSQL, upgrade, puis downgrade -1, puis upgrade : OK. `alembic check` ne
    signale que l'écart déjà connu `audit_events.sequence` (E2-13), rien sur `clients`.
  - **Parcours réel** (curl) : 2 refus sur le défi 1 et 1 refus sur le défi 2 (faux visage) ; le défi 2
    passe à `blocked`. Le défi suivant donne `HTTP/1.1 429` avec `retry-after: 900` et
    `fallback_required`. Les événements sont `verification_rejected` ×3, `challenge_blocked`,
    `client_blocked` et `challenge_refused_fallback_required`. `/audit/integrity` donne `valid: true`, et
    le pseudonyme n'apparaît dans aucun événement.
- **Non fait** : pas de test PostgreSQL spécifique pour deux `/verify` simultanés du même client. Il
  demanderait le module biométrique et le chiffrement dans des threads. Le verrou `FOR UPDATE` est le même
  mécanisme que celui déjà testé pour les débits.
- **Commit suggéré** :
  ```
  fix(backend): limit biometric failures per client and direct to branch fallback (E2-3)
  ```
- **À valider par l'étudiant 2**, et par **l'étudiant 3** (E3-4 : code `fallback_required`, `Retry-After`
  et événements d'audit).

---

## G6. Points mineurs de l'étudiant 2 : E2-11, E2-12, E2-16, E2-1

- **Identifiants de l'audit** : E2-11, E2-12, E2-16 (mineurs) et E2-1 (CORS, contourné côté frontend
  par la même origine).
- **Fichiers modifiés** :
  - `backend/app/schemas/verification.py` et `backend/app/schemas/withdrawal.py` : sérialiseur de montant ;
  - `backend/app/config.py` : `cors_origins()` ;
  - `backend/app/cors.py` (nouveau) : `install_cors(app)` ;
  - `backend/app/main.py` : appel à `install_cors(app)` ;
  - `backend/app/tests/test_amounts.py` (nouveau, 3 tests) et `backend/app/tests/test_cors.py` (nouveau, 7 tests) ;
  - `.env.example`, `backend/README.md`, `docs/api.md`, `docs/contracts.md`.
- **Ce qui a changé** :
  1. **E2-11, montants** : `ChallengeOut.amount` (`/auth/challenge`) et `WithdrawalOut.amount`
     (`/withdrawals/authorize`, `/withdrawals/alternative`) passent par `format_amount` (G1). Ils sont
     toujours écrits en **chaîne à 2 décimales** (`"1000.00"`).
     - Avant, la première réponse renvoyait le montant tel qu'il avait été reçu (`"300"`) et le rejeu
       idempotent la valeur relue en base (`"300.00"`).
     - Le type OpenAPI était déjà `string` : `docs/openapi.json` est **inchangé** (vérifié).
     - `/auth/approval` ne renvoie aucun montant (`{approval_token, operation_digest, expires_in}`), donc
       rien à changer.
     - Les requêtes acceptent toujours un nombre ou une chaîne. `X-Transaction-Signature` n'est pas touché :
       le serveur normalise toujours le montant avec `canonical_amount`.
  2. **E2-12** : `docs/api.md` précise que `verification_id` (renvoyé par `/verify`) est la valeur à
     envoyer comme `session_id` à `/auth/totp/verify` et à `/withdrawals/authorize`, et qu'il vaut `null`
     après un rejet. Aucun champ n'est ajouté à `/verify`. Une note sur le format des montants est ajoutée.
  3. **E2-16** : dans `docs/contracts.md`, la phrase sur l'implémentation « provisoire » est remplacée :
     - les gabarits sont chiffrés en AES-256-GCM (étudiant 3, `AesGcmTemplateCipher`) ;
     - `TestOnlyCipher` a été supprimé.

     Le reste du contrat est inchangé.
  4. **E2-1, CORS facultatif** : sans `CORS_ORIGINS`, ou si elle est vide, **aucun middleware** n'est
     installé et le comportement est inchangé. Avec une liste d'origines séparées par des virgules,
     `CORSMiddleware` est installé avec :
     - `allow_origins` = cette liste ; `*` est refusé : `ValueError` au démarrage, avec un message clair ;
     - `allow_methods` GET, POST, PUT, DELETE ;
     - `allow_headers` `Authorization`, `Content-Type`, `X-Supervisor-Approval` ;
     - `expose_headers` `Retry-After` ;
     - `allow_credentials=False`.

     `X-ATM-*` et `X-Transaction-Signature` ne sont **jamais** autorisés : un navigateur ne signe jamais
     en tant que DAB.
  5. **Retouche de documentation du G5** : dans `docs/api.md`, la phrase « une image refusée compte » est
     précisée : les erreurs de capture comptent, les erreurs côté serveur non.
- **Gestionnaire d'erreurs du G3 et réponses préalables** :
  - `CORSMiddleware` enveloppe le gestionnaire d'exceptions (`ExceptionMiddleware`) : il répond lui-même
    aux requêtes préalables, que le gestionnaire du G3 ne touche donc pas, et il ajoute ses en-têtes aux
    erreurs 4xx. En revanche, `ServerErrorMiddleware` reste **à l'extérieur** de CORS : un 500 inattendu
    (`internal_error`) revient **sans** `Access-Control-Allow-Origin`. En développement multi-origine, le
    navigateur affiche alors une erreur CORS au lieu du 500 ; le déploiement nginx, en même origine, n'est
    pas concerné (documenté dans `docs/api.md` et `backend/README.md`).
  - Une requête préalable refusée (origine ou en-tête interdit) reçoit le `400` en **texte brut** de
    Starlette (« Disallowed CORS headers »), et non le format `{code, message}`. Seul le navigateur lit ces
    réponses ; c'est le comportement standard, et il n'a pas été modifié.
  - Sans `CORS_ORIGINS`, un `OPTIONS` reçoit le `405 method_not_allowed` habituel, au format unique.
  - Une origine non autorisée ne reçoit jamais `Access-Control-Allow-Origin`. Starlette ajoute seulement
    `Access-Control-Expose-Headers`, sans effet sans `Allow-Origin`.
- **Pourquoi** :
  - formats de montant incohérents pour le frontend (E2-11) ;
  - lien `verification_id` / `session_id` non documenté (E2-12) ;
  - document de contrat obsolète (E2-16) ;
  - CORS utile si un portail est servi sur une autre origine, sans jamais exposer le DAB (E2-1).
- **Comment tester** :
  ```bash
  python -m pytest -q -p no:cacheprovider backend/app/tests/test_amounts.py backend/app/tests/test_cors.py
  ```
  - **Montants** :
    - `/auth/challenge` avec `100`, `"100"`, `99.5` et `"12.30"` renvoie `"100.00"`, `"100.00"`,
      `"99.50"` et `"12.30"` ;
    - un retrait demandé à `"300"` renvoie `"300.00"`, à l'appel comme au rejeu, avec des réponses
      identiques ;
    - même chose pour le secours.
  - **CORS** :
    - sans la variable : aucun en-tête `Access-Control-*`, et `OPTIONS` donne 405 au format unique ;
    - origine autorisée : 200 et les en-têtes attendus, y compris sur une erreur 429 (`Retry-After` exposé) ;
    - origine non autorisée : pas d'`Allow-Origin` ;
    - `x-atm-signature`, `x-atm-id` ou `x-transaction-signature` demandés en préalable : 400 ;
    - `*` refusé.
  - **Parcours réel** (`CORS_ORIGINS=http://localhost:5173`) :
    - le DAB signe toujours correctement : `/auth/challenge` renvoie `"amount":"1000.00"` et
      `/withdrawals/authorize` renvoie 200 `"amount":"1000.00"` ;
    - `/auth/approval` : 200, champs `approval_token`, `expires_in` et `operation_digest` ;
    - `/withdrawals/alternative` (client bloqué au G5) : 200 `"amount":"1.00"`, et le rejeu renvoie la
      même réponse ;
    - préalable autorisé : 200 avec `access-control-allow-origin: http://localhost:5173` ;
    - préalable avec `x-atm-signature` : 400 « Disallowed CORS headers » ;
    - origine non autorisée : pas d'`allow-origin`.
- **Commit suggéré** :
  ```
  fix(backend): 2-decimal amounts, optional CORS without ATM headers, doc fixes (E2-11, E2-12, E2-16, E2-1)
  ```
- **À valider par l'étudiant 2**, et par l'étudiant 4 pour la note CORS et le format des montants dans
  `api.js`.

---

## G7. E3-3 : les connexions réussies ne consomment plus le quota par IP, et le 429 porte `Retry-After`

- **Identifiant de l'audit** : E3-3 (étudiant 3).
- **Historique** : le premier tour de ce groupe (« ne compter que les échecs », avec `check()` puis `hit()`,
  et une remise à zéro de l'IP après un succès) a été **refusé** par la relecture, à cause de deux failles
  décrites plus bas. Cette section décrit la version corrigée : « réservation puis remboursement au
  succès ».
- **Fichiers modifiés** :
  - `security/rate_limiting/limiter.py` : nouvelles méthodes `refund()`, `check()` et `retry_after()`.
    L'erreur `RateLimitError` porte les secondes restantes. `hit()` garde son comportement et renvoie en
    plus le début de la fenêtre où il a compté (les autres appelants, comme le TOTP, l'ignorent).
    `check()` n'est **plus utilisé par `/auth/login`** depuis le tour 2 : il est conservé pour l'API du
    limiteur et ses tests ;
  - `security/errors.py` : attribut `RateLimitError.retry_after` (par défaut `None`) ;
  - `backend/app/security_boundary.py` : `http_error` ajoute `Retry-After` quand l'erreur le porte ;
  - `backend/app/routers/auth.py` : `/auth/login` réserve, puis rembourse au succès ;
  - `backend/app/tests/test_login_limits.py` (nouveau, 11 tests) et `security/tests/test_rate_limiting.py`
    (3 tests ajoutés) ;
  - `security/README.md` et `backend/README.md` : quotas, et note sur le proxy.
- **Avant le groupe** : `/auth/login` faisait `hit()` sur l'IP (20 par fenêtre de 5 min), puis sur le
  compte (5), **avant** de vérifier le mot de passe. Le compte était remis à zéro après un succès, mais
  l'IP jamais : 20 connexions **réussies** depuis la même IP donnaient un 429, et derrière nginx toute
  l'agence partage cette IP.
- **Ce qui a changé : réservation puis remboursement au succès** :
  1. **Au début de la requête**, avant Argon2, `LOGIN_IP_LIMITER.hit(ip)` puis `LOGIN_LIMITER.hit(compte)`
     : la réservation se fait comme avant le groupe, de façon atomique, sous le verrou du limiteur.
     - Si l'IP est épuisée : 429, `staff_login_blocked`, et le compte n'est pas touché.
     - Si le compte est épuisé : 429, `staff_login_blocked`, et l'unité d'IP de **cette** requête est
       rendue (`refund`). Une tentative refusée sans vérification de mot de passe ne coûte donc rien à
       l'IP.
  2. **Échec** (mot de passe faux, utilisateur inconnu, compte inactif) : rien de plus, l'essai est déjà
     compté. `staff_login_failed` est écrit comme avant.
  3. **Succès** : `LOGIN_LIMITER.reset(compte)`, donc le compte légitime repart à zéro comme avant, et
     `LOGIN_IP_LIMITER.refund(ip)`, qui rend **uniquement** l'unité réservée par cette requête. Le compteur
     d'IP n'est **jamais** remis à zéro.
  4. **`refund(key, window_start=None)`** retire 1 sous le même verrou que `hit()`. Il ne descend jamais
     sous 0, n'a aucun effet sur une clé inconnue ou une fenêtre expirée, et ne déplace pas le début de la
     fenêtre. `/auth/login` lui passe la valeur renvoyée par `hit()` : une unité n'est rendue qu'à la
     fenêtre qui l'a réservée. Si la fenêtre a changé pendant la requête, une requête lente ne peut pas
     retirer un échec de la nouvelle fenêtre. `refund(key)` sans fenêtre garde son comportement.
  5. **429** : le corps garde la même forme, `{"detail":{"code":"rate_limited","message":"Too many
     attempts; retry in N seconds"}}`. N est le temps **restant** de la fenêtre, et l'en-tête
     `Retry-After: N` est ajouté.
     - Comme `http_error` est commun, le 429 du limiteur TOTP (`/auth/totp/verify`) reçoit aussi
       `Retry-After`.
  6. **Effets** :
     - les succès ne consomment rien : 25 connexions de suite donnent 25 × 200, ce qui est l'objectif de
       E3-3 ;
     - les échecs d'une IP restent sur une fenêtre fixe que personne ne peut vider ;
     - plus aucune course n'est possible.
- **Pourquoi pas la version du premier tour** :
  - **Course** : `check()` ne comptait rien et `hit()` n'intervenait qu'après Argon2. Des requêtes
    simultanées passaient donc toutes `check()` avant qu'une seule soit comptée : 40 mauvais mots de passe
    simultanés donnaient 40 × 401. Réserver d'abord rend l'opération atomique.
  - **Spraying** : remettre l'IP à zéro après un succès permettait à quelqu'un qui possède **un** compte
    valide d'effacer ses échecs. Avec 19 échecs puis 1 succès, le compteur repartait de zéro. Dans un
    spraying (un mot de passe, beaucoup de comptes), chaque compte ne subit qu'un échec et la limite par
    compte ne se déclenche jamais : environ 50 000 essais par heure depuis une seule IP, au lieu de 240.
    Le remboursement ne rend que l'unité de la requête réussie.
- **Non corrigé dans ce groupe** : la lecture de `X-Forwarded-For`. L'en-tête est falsifiable : le lire
  dans le code permettrait de contourner le limiteur par IP. La procédure est documentée à la place (dans
  `backend/README.md` et `security/README.md`) : derrière nginx, lancer uvicorn avec `--proxy-headers
  --forwarded-allow-ips=<IP du proxy>` pour que `request.client.host` soit l'IP réelle, et jamais avec
  `'*'`.
- **Comment tester** :
  ```bash
  python -m pytest -q -p no:cacheprovider backend/app/tests/test_login_limits.py security/tests/test_rate_limiting.py
  ```
  Les tests utilisent des limiteurs neufs avec une horloge simulée.
  - **Connexions réussies** : 25 de suite depuis la même IP donnent 25 × 200, sans aucun
    `staff_login_blocked`.
  - **Blocage** : 5 échecs donnent 5 × 401, puis un 429 (même avec le bon mot de passe) avec
    `Retry-After` égal au temps restant. On compte 5 `staff_login_failed` et 1 `staff_login_blocked`, et
    la chaîne d'audit reste valide.
  - **Fenêtre** : le blocage se lève à son expiration.
  - **Succès** : il remet le compte à zéro, mais l'IP garde ses échecs ; seule l'unité de la requête
    réussie est rendue.
  - **Anti-spraying** : avec des succès intercalés, le 429 tombe quand même au 21e échec depuis la même
    IP, et même le compte valide est refusé jusqu'à la fin de la fenêtre.
  - **Compte bloqué** : les tentatives qu'il refuse ne consomment pas le quota d'IP.
  - **Concurrence** : 20 requêtes simultanées avec un mauvais mot de passe, et une vérification ralentie à
    0,3 s pour simuler Argon2, donnent au plus 5 × 401, le reste en 429. Ce test vise la course du
    tour 1, où toutes les requêtes passaient `check()` pendant la pause ; il n'a pas été rejoué sur cette
    version, non conservée. La relecture a mesuré la course sur le vrai serveur : 40 × 401 au tour 1,
    5 × 401 et 35 × 429 au tour 2.
  - **Échecs comptés** : un utilisateur inconnu et un compte inactif comptent comme des échecs.
  - **Isolation** : des échecs sur A ne bloquent pas B depuis une autre IP.
  - **Limite par IP** : 20 échecs sur des noms différents donnent un 429 pour cette IP seulement.
  - **TOTP** : le 429 de `/auth/totp/verify` porte `Retry-After`.
  - **`refund`** : jamais sous 0, sans effet sur une clé inconnue ou une fenêtre expirée, et le début de
    fenêtre est conservé. Lié à sa fenêtre : `hit`, puis l'horloge avance au-delà de la fenêtre, puis
    5 `hit`, puis `refund` avec l'ancienne fenêtre, et le compteur reste à 5. `check()` ne compte rien.
  - **Parcours réel** (curl, même IP) :
    - 22 connexions réussies de suite → **22 × 200** ;
    - 40 mauvais mots de passe **simultanés** sur `supervisor1` → **5 × 401 et 35 × 429**,
      `retry-after: 300` ;
    - **mini spraying** : 30 tentatives en échec sur des comptes inconnus et sur `agent1`, avec un
      succès `admin1` toutes les 5 tentatives :
      - `agent1` passe en 429 après ses 5 échecs (limite par compte, IP remboursée) ;
      - le 429 de l'IP tombe à la **21e tentative en échec comptée sur l'IP** ;
      - les succès `admin1` qui suivent sont eux aussi refusés.
- **Commit suggéré** :
  ```
  fix(securite): count only failed logins in the IP rate limiter and send Retry-After (E3-3)
  ```
- **À valider par l'étudiant 3.**

---

## G8. E3-2 : rôle auditeur et routes branchées sur la matrice de permissions

> **IMPORTANT (changement visible pour le frontend et l'étudiant 4)**
> - **L'administrateur (`admin`) ne peut plus lire le journal d'audit** : `GET /audit/events` et
>   `GET /audit/integrity` lui répondent désormais **403**. Il ne garde que `/metrics`.
> - **Un nouveau rôle `auditor` apparaît dans la réponse de `/auth/login`** (champ `role`). Les
>   valeurs possibles sont maintenant `agent`, `supervisor`, `auditor` et `admin`. Le compte de
>   démonstration `auditor1` est créé par le seed ; c'est lui qui lit le journal.

- **Audit** : E3-2. Le document prévoit un rôle auditeur en lecture du journal, et une matrice de
  permissions qui décide des accès. Le code n'avait que trois rôles, et chaque route testait des
  ensembles de rôles écrits en dur (`require_agent`, `require_supervisor`, `require_admin`), si bien
  que `ROLE_PERMISSIONS` n'était appliquée nulle part. L'admin lisait le journal.
- **Fichiers modifiés** :
  - `security/authorization/roles.py`, `security/authorization/permissions.py` ;
  - `backend/app/security_boundary.py` ;
  - `backend/app/routers/accounts.py`, `audit.py`, `auth.py`, `clients.py`, `enrollment.py`,
    `metrics.py`, `templates.py`, `withdrawals.py` ;
  - `backend/app/schemas/security.py` (description du champ `role` seulement) ;
  - `backend/seed.py` ;
  - `backend/app/tests/test_security_flow.py`, `security/tests/test_rbac.py` (adaptés) ;
  - `backend/app/tests/test_rbac_http.py` (nouveau) ;
  - `backend/README.md`, `security/README.md`, `docs/api.md`, `docs/openapi.json`.
- **Ce qui a changé** :
  - `Role.AUDITOR = "auditor"`, et deux permissions nouvelles : `execute_alternative` et
    `view_metrics`.
  - La matrice `ROLE_PERMISSIONS` :

    | Rôle | Permissions |
    |---|---|
    | `agent` | `enroll_client`, `view_clients`, `execute_alternative` |
    | `supervisor` | `enroll_client`, `view_clients`, `manage_templates`, `suspend_account`, `issue_approval` |
    | `auditor` | `view_audit` |
    | `admin` | `view_metrics` |

    Personne ne détient à la fois `issue_approval` et `execute_alternative` : l'agent qui exécute
    le retrait de secours ne peut pas s'approuver lui-même.
  - `backend/app/security_boundary.py` : les trois gardes écrits en dur sont **remplacés** par une
    seule fabrique `require(permission)`, qui vérifie `has_permission(actor.role, permission)`. Elle
    répond **401** sans jeton valide, et **403**
    `{"code":"authorization_failed","message":"Permission '<permission>' required"}` sinon. Le
    garde porte un attribut `required_permission`, ce qui permet au test de dérive de lire la
    permission de chaque route.
  - Routes :

    | Route | Permission | Avant | Après |
    |---|---|---|---|
    | `POST /enroll`, `GET /clients*` | `enroll_client` / `view_clients` | agent, superviseur | inchangé |
    | `POST /accounts/{id}/suspend` et `/reactivate`, `PUT`/`DELETE /templates/{id}`, `POST /auth/approval` | `suspend_account` / `manage_templates` / `issue_approval` | superviseur | inchangé |
    | `POST /withdrawals/alternative` | `execute_alternative` | agent | agent **strict** (le contrôle dans la route est conservé) |
    | `GET /metrics` | `view_metrics` | admin | inchangé |
    | `GET /audit/events`, `GET /audit/integrity` | `view_audit` | **admin** | **auditor seulement** |

  - Seed : `auditor1` est ajouté à `agent1`, `supervisor1` et `admin1`.
  - Aucune migration : `users.role` est une simple colonne `String(30)` sans contrainte, et
    `TokenOut.role` reste un `str` (seule sa description OpenAPI liste les quatre rôles).
  - Contrats inchangés : noms des routes, réponses de `/verify` et de l'enrôlement.
- **Pourquoi** :
  - séparation des tâches demandée par le document : celui qui administre ne contrôle pas le
    journal ;
  - une matrice unique, appliquée réellement aux routes et vérifiée par un test, ne peut plus
    s'écarter du code en silence.
- **Comment tester** :
  - `python -m pytest -q -p no:cacheprovider biometrics/tests backend/app/tests security/tests` :
    **194 passed, 2 skipped** ;
  - PostgreSQL (`TEST_DATABASE_URL=... test_postgres_concurrency.py`) : 2 passed.
  - **Tests adaptés** (ils supposaient l'admin sur le journal) :
    - `backend/app/tests/test_security_flow.py::test_staff_jwt_rbac_and_audit_integrity` : l'admin
      reçoit maintenant 403 sur `/audit/events`, et c'est un auditeur (`auditor-e2e`, ajouté à la
      fixture) qui lit le journal ;
    - `security/tests/test_rbac.py::test_supervisor_and_admin_hold_their_extra_permissions`,
      renommé `test_supervisor_auditor_and_admin_hold_their_extra_permissions` ;
    - `security/tests/test_rbac.py::test_require_permission_raises_for_missing_permission` utilise
      le rôle auditeur.
  - **Tests ajoutés** :
    - `security/tests/test_rbac.py::test_matrix_matches_the_documented_roles` : matrice exacte,
      personne n'a à la fois approbation et exécution, chaque permission est détenue par un rôle ;
    - `backend/app/tests/test_rbac_http.py` :
      - `test_every_route_asks_for_exactly_the_documented_permission` : **test de dérive**. Il
        parcourt toutes les routes de l'application et vérifie que chacune demande exactement la
        permission prévue, et que les autres routes (login, challenge, `/verify`, TOTP,
        `/withdrawals/authorize`) n'en demandent aucune ;
      - `test_without_token_every_staff_route_is_401` ;
      - `test_a_signed_atm_identity_has_no_staff_access` : une requête DAB signée reçoit 401 sur
        toutes les routes du personnel ;
      - `test_role_by_route_matrix[agent|supervisor|auditor|admin]` : matrice complète rôle ×
        route, avec 403 et le message exact pour les rôles non autorisés ;
      - `test_auditor_and_admin_scopes` : l'auditeur lit le journal mais reçoit 403 sur `/clients`
        et `/metrics` ; l'admin reçoit 403 sur le journal, `/clients` et les gabarits, et 200 sur
        `/metrics` ; `/auth/login` renvoie `role = "auditor"`.
  - **Parcours réel** (`flow_e2e.sh`, le journal y est désormais lu avec `auditor1`) :
    - retrait accepté : HTTP 200,
      `{"transaction_id":"…","status":"accepted","amount":"1000.00"}` ;
    - `/audit/integrity` lu par `auditor1` : `{"valid":true,…}` ;
    - `/auth/login` pour `auditor1` → `role` = `auditor` ;
    - `auditor1 GET /audit/events` → **200** ;
    - `admin1 GET /audit/events` → **403** `Permission 'view_audit' required` ;
    - `auditor1 GET /clients` → **403** `Permission 'view_clients' required` ;
    - `agent1 GET /audit/events` → **403** ;
    - `admin1 GET /clients` → **403** ;
    - `auditor1 GET /metrics` → **403** `Permission 'view_metrics' required`.
- **Commit suggéré** :
  ```
  fix(securite): add auditor role and wire routes to the permission matrix (E3-2)
  ```
- **À valider par l'étudiant 3.** À signaler à l'étudiant 4 (frontend) : le journal doit être lu
  avec un compte `auditor`, et l'interface doit accepter le rôle `auditor` renvoyé par
  `/auth/login`.

---

## G9. E3-7, E3-8, E3-13 et nom de l'événement de retrait

- **Audit** : E3-7 (500 quand une clé manque), E3-8 (CNIE dans le QR TOTP), E3-13 (messages
  d'erreur du DAB énumérables), et l'événement `withdrawal_withdrawal`.
- **Fichiers modifiés** :
  - `security/errors.py`, `security/authentication/atm_auth.py` ;
  - `backend/app/errors.py`, `backend/app/security_boundary.py`, `backend/app/routers/auth.py` ;
  - `backend/app/routers/audit.py` (retouche : 503 sur `/audit/integrity` sans clé) ;
  - `backend/app/services/enrollment_service.py`, `backend/app/services/withdrawal_service.py` ;
  - tests : `backend/app/tests/test_missing_keys.py` (nouveau), `test_enrollment.py`,
    `test_security_flow.py`, `test_audit_events.py`,
    `backend/app/tests/test_client_attempts.py` (retouche : message générique),
    `security/tests/test_atm_auth.py`, `security/tests/test_audit_chain.py` ;
  - `docs/api.md`, `security/README.md`, `docs/corrections_etudiants_2_3.md`.
  - `docs/openapi.json` a été régénéré mais il est **identique** (aucun schéma ne change) :
    il est donc **absent** de `patches/G9.patch`.
  - Vérification (consolidation G12) : un script compare la liste « Fichiers » de chaque
    section à `grep '^diff' patches/Gn.patch`. Les seuls écarts étaient ceux de G9, corrigés
    ici ; G1 à G8, G10 et G12 sont conformes.

### E3-7 : 503 propre quand une clé de sécurité manque

- **Ce qui a changé** :
  - `backend/app/errors.py` : nouveau gestionnaire pour toute `SecurityError` qui sort d'une
    route. Il renvoie le statut porté par l'exception et `exc.as_detail()`, au format
    `{code, message}` (et `Retry-After` pour un 429). Pour une `SecurityConfigurationError`,
    il écrit la vraie raison (par exemple `JWT_SECRET must be set`) dans le journal du
    serveur (`logger.error`).
  - `security/errors.py` : `SecurityConfigurationError.as_detail()` renvoie toujours
    `{"code":"security_misconfigured","message":"Security service is not configured"}`.
    Le message interne (`exc.message`) est conservé pour les journaux. Le code
    `security_misconfigured` existait déjà et est documenté ; il est gardé tel quel (stable).
    Cela couvre aussi les routes qui passaient déjà par `http_error` (`get_atm`,
    `get_actor`), qui renvoyaient 503 mais avec le nom de la variable dans le message.
  - `/auth/login` :
    - **retouche de la relecture** : `jwt_secret()` et `audit_hmac_key()` sont lus **au tout
      début**, avant tout `hit()` du limiteur et avant la vérification du mot de passe. Un
      serveur mal configuré répond 503 quel que soit le mot de passe, sans consommer de
      quota ;
    - le jeton est aussi émis **avant** l'écriture de l'événement `staff_login`. Si le
      jeton ne peut pas être émis, rien n'est journalisé ni validé (503).
- **Avant / après** (même test lancé sur `snap/G8`, puis sur G9) :
  - avant : `/auth/login` sans `JWT_SECRET` → **500** (exception non gérée). Avec
    seulement la clé d'audit, `staff_login` était validé avant l'échec du jeton. Les autres
    routes renvoyaient 503 avec `"JWT_SECRET must be set"`, `"ATM_KEYS must be set"`, etc.
    dans la réponse ;
  - après : 503 `security_misconfigured` partout, sans nom de variable ni trace.
- **Non fait volontairement** : pas de contrôle bloquant au démarrage (voir le
  récapitulatif).
- **Retouche de la relecture** : `/audit/integrity` avec un jeton valide mais sans
  `AUDIT_HMAC_KEY` répond maintenant **503 `security_misconfigured`** (la route lit la clé
  avant de vérifier la chaîne). Avant, il répondait 200
  `{"valid":false,"reason":"security_misconfigured"}`, ce qui ressemblait à une chaîne
  cassée. La fonction `verify_stored_chain` du service n'est pas modifiée.
- **Retouche de la relecture : 500 `server_misconfigured`** (`DEMO_INITIAL_BALANCE` en G2,
  `CLIENT_MAX_FAILED_VERIFICATIONS` et `CLIENT_FAILED_WINDOW_SECONDS` en G5). Le message
  de la réponse est désormais générique, `"Server misconfiguration"`, avec le code
  `server_misconfigured`. Le nom de la variable n'apparaît que dans `logger.error`
  (`enrollment_service`, `withdrawal_service`), jamais avec sa valeur. Tests adaptés :
  `test_enrollment.py::test_invalid_demo_initial_balance_refuses_enrollment` et
  `test_client_attempts.py::test_invalid_limit_settings_fail_explicitly`.

### E3-8 : le QR TOTP ne contient plus la CNIE

- `enrollment_service.py` : `provisioning_uri(secret, account_name=client.id)` remplace
  `account_name=cnie`. L'URI devient
  `otpauth://totp/Biometric%20ATM%20%28demo%29%3A<client_id>?secret=…&issuer=Biometric%20ATM%20%28demo%29&…`.
- La forme de `totp_uri` et celle du secret ne changent pas, et la réponse d'enrôlement reste
  `{status, message, client_id, totp_uri}`.
- Conséquence pour l'usager : l'application d'authentification affiche l'identifiant du
  client au lieu de la CNIE. Un secret déjà enrôlé reste valable (le libellé n'entre pas
  dans le calcul du code).

### E3-13 : échecs d'authentification du DAB non énumérables

- `atm_auth.verify_request` :
  - les contrôles qui ne dépendent pas du DAB (en-têtes présents, format du nonce, format de
    l'horodatage, dérive d'horloge) passent **avant** la recherche du secret. Auparavant,
    « Unknown ATM device » sortait avant eux : avec un nonce trop court, un identifiant
    inconnu répondait « Unknown » et un identifiant connu « Malformed nonce » ;
  - un identifiant inconnu et une signature fausse lèvent la **même** erreur :
    401 `authentication_failed`, « Invalid ATM authentication ». Dans les deux cas, un HMAC
    est calculé (avec un secret factice quand l'identifiant est inconnu), pour que le temps
    de réponse soit comparable ;
  - le nonce n'est consommé (409 `replay_detected` au rejeu) qu'après une signature valide :
    une requête refusée ne « brûle » pas son nonce, et le 409 ne peut pas sortir pour un
    identifiant inconnu.
- `security_boundary.require_signed_transaction` : « Unknown ATM device » devient lui aussi
  « Invalid ATM authentication ».
- Inchangés : « Missing ATM authentication headers », les messages de format et d'horloge
  (401), le rejeu (409), et le 403 « ATM device is not active » après une signature valide.
- `MESSAGE_CODES` n'a pas besoin de changer : ces erreurs portent déjà un détail
  `{code, message}`. Le test de couverture (`test_errors.py`) passe.

### Nom de l'événement de retrait exécuté

- `withdrawal_service.debit()` n'écrit plus `f"withdrawal_{kind}"` mais
  `EXECUTED_EVENTS[kind]` : `withdrawal_executed` pour le retrait DAB (au lieu de
  `withdrawal_withdrawal`), et `withdrawal_alternative` (inchangé) pour le secours.
- Usages mis à jour : `test_audit_events.py`, `security/tests/test_audit_chain.py`, et
  `docs/api.md` (section « Journal d'audit »). Les READMEs ne listent pas les événements :
  rien à changer. Aucun usage dans `frontend/`.
- **Base existante** : les anciens événements gardent le nom `withdrawal_withdrawal`
  (journal en ajout seul, chaîné par HMAC). Un lecteur du journal doit accepter les deux
  noms.

### Comment tester

- Suite complète : **210 passed, 2 skipped** après les retouches (208 au premier tour,
  194 avant le groupe). PostgreSQL : 2 passed.
- Tests ajoutés :
  - `test_missing_keys.py` (sans clés, un test par route) :
    - `test_login_without_jwt_secret_is_503_and_journals_no_success` : aucun `staff_login`
      en base, et `JWT_SECRET` présent dans le journal du serveur ;
    - `test_login_without_any_key_is_503` ;
    - `test_enroll_without_keys_is_503` : sans aucune clé, et sans la seule clé des gabarits ;
    - `test_challenge_without_keys_is_503` ;
    - `test_audit_without_keys_is_503` : `/audit/events` et `/audit/integrity` ;
    - `test_audit_integrity_without_audit_key_is_503` ;
    - `test_login_misconfiguration_is_503_whatever_the_password_and_uses_no_quota` : avec le
      bon et avec un mauvais mot de passe, 8 essais sans `JWT_SECRET` donnent 8 × 503 (jamais
      401 ni 429), aucun quota n'est consommé, et une connexion juste après est acceptée.

    Chaque réponse 503 est comparée exactement, et aucun nom de variable ni trace n'y figure.
  - `test_enrollment.py::test_totp_uri_label_is_the_client_id_without_personal_data` :
    libellé = émetteur + `client_id`, émetteur inchangé, et ni CNIE, ni nom, ni téléphone,
    ni email.
  - `test_atm_auth.py` :
    - `test_unknown_device_and_bad_signature_give_the_same_error` ;
    - `test_format_checks_run_before_the_device_lookup` ;
    - `test_unknown_device_does_not_consume_the_nonce`.
  - `test_security_flow.py::test_unknown_atm_and_forged_signature_get_identical_responses`,
    en HTTP : même statut, même corps et même `WWW-Authenticate`.
  - `test_audit_events.py::test_executed_withdrawal_event_names_are_stable`, et vérification
    de `withdrawal_alternative` dans `test_alternative_refusals_are_audited`.
- Parcours réel (curl, `DEMO_INITIAL_BALANCE=5000.00`) :
  - retrait accepté : HTTP 200 `{"transaction_id":"…","status":"accepted","amount":"1000.00"}`,
    et `/audit/integrity` → `{"valid":true,…}` ;
  - `totp_uri` d'un enrôlement réel :
    `otpauth://totp/Biometric%20ATM%20%28demo%29%3A<client_id>?secret=…&issuer=Biometric+ATM+%28demo%29&algorithm=SHA1&digits=6&period=30`.
    La CNIE est absente, le `client_id` est présent ;
  - DAB inconnu et signature fausse : tous deux `401`,
    `{"detail":{"code":"authentication_failed","message":"Invalid ATM authentication"}}`,
    `WWW-Authenticate: Bearer`, corps identiques octet pour octet ;
  - serveur lancé **sans `JWT_SECRET`** : `POST /auth/login` → `503`
    `{"detail":{"code":"security_misconfigured","message":"Security service is not configured"}}`.
    Le journal du serveur contient
    `Security configuration error on POST /auth/login: JWT_SECRET must be set` ;
  - serveur lancé **sans aucune clé** : `/auth/login`, `/enroll`, `/auth/challenge` et
    `/audit/events` → le même 503 ;
  - en base : le nouveau retrait est journalisé `withdrawal_executed`, à côté des anciens
    `withdrawal_withdrawal` laissés tels quels.
- **Commit suggéré** :
  ```
  fix(securite): 503 on missing keys, TOTP label without CNIE, uniform ATM auth errors, event naming (E3-7, E3-8, E3-13)
  ```
- **À valider par l'étudiant 3.** À signaler à l'étudiant 4 (frontend) : le message
  « Invalid ATM authentication » remplace « Unknown ATM device » et « Invalid ATM
  signature » ; l'événement `withdrawal_executed` remplace `withdrawal_withdrawal`.

---

## G10. E3-6 : déconnexion avec révocation du jeton (`/auth/logout`) et `/auth/me`

- **Audit** : E3-6. Il n'y avait ni déconnexion ni révocation : le `jti` était émis mais
  jamais vérifié, un jeton volé restait valable 900 s, et le portail ne pouvait connaître
  l'utilisateur connecté qu'en décodant le jeton.
- **Fichiers** :
  - nouveaux : `backend/alembic/versions/0004_revoked_tokens.py`,
    `backend/app/tests/test_logout.py` ;
  - modifiés : `backend/app/models/security.py`, `backend/app/models/__init__.py`,
    `backend/app/schemas/security.py`, `backend/app/security_boundary.py`,
    `backend/app/routers/auth.py`, `backend/app/tests/test_rbac_http.py`, `docs/openapi.json`,
    `docs/api.md`, `security/README.md`, `backend/README.md`.
- **Ce qui a changé** :
  - **Stockage** : migration `0004_revoked_tokens` (`down_revision = 0003_client_failures` ;
    0001 à 0003 ne sont pas touchées). Elle crée la table `revoked_tokens` :
    - `jti` `VARCHAR(64)`, clé primaire ;
    - `expires_at` `timestamptz`, avec l'index `ix_revoked_tokens_expires_at` ;
    - `revoked_at` `timestamptz`.

    Le modèle `RevokedToken` est dans `models/security.py`. Il n'y a pas de stockage en
    mémoire : la révocation survit à un redémarrage et vaut pour tous les processus.
  - **`POST /auth/logout`** (tout rôle du personnel authentifié) :
    - il supprime d'abord les révocations déjà expirées (nettoyage opportuniste, sans tâche
      de fond) ;
    - il enregistre le `jti` du jeton présenté avec son `exp` ;
    - il écrit l'événement `staff_logout` (`actor_id` = l'utilisateur, `detail` = son rôle ;
      ni le jeton ni le `jti`) ;
    - il répond 200 `{"status":"logged_out"}`.

    Deux déconnexions simultanées avec le même jeton : la seconde reçoit 401 (conflit de clé
    primaire intercepté), jamais 500.
  - **`get_actor`** : les contrôles existants (jeton, utilisateur actif, rôle inchangé) gardent
    leur ordre. Un seul contrôle est ajouté **après** eux : une lecture par clé primaire dans
    `revoked_tokens`. Un jeton révoqué reçoit le 401 habituel,
    `{"code":"authentication_failed","message":"Token is no longer valid"}`, avec
    `WWW-Authenticate: Bearer`. `Actor` porte en plus, avec des valeurs par défaut,
    `username`, `token_jti` et `token_expires_at` : les constructions existantes
    `Actor(id, role)` ne changent pas.
  - **`GET /auth/me`** (tout rôle du personnel) renvoie
    `{"user_id","username","role","expires_at"}`, rien d'autre.
    - Choix : `expires_at` est l'expiration du jeton présenté, en ISO 8601 UTC (par exemple
      `"2026-12-08T19:48:16Z"`) ; le nombre de secondes restantes est déjà dans
      `expires_in` à la connexion.
    - Jamais le hash du mot de passe, le jeton ni le `jti`.
  - **RBAC** : ces deux routes ne demandent aucune permission, seulement un jeton valide.
    Le test de dérive (`test_rbac_http.py`) a maintenant une liste d'exceptions **explicite
    et minimale**, `AUTHENTICATED_ONLY_ROUTES = {GET /auth/me, POST /auth/logout}`. Une
    phrase explique pourquoi : elles ne portent que sur la session de l'appelant. Le test
    vérifie qu'elles dépendent bien de `get_actor`, et reste strict pour toutes les autres
    routes.
- **Pourquoi** : un jeton volé ou une session laissée ouverte doivent pouvoir être coupés
  avant les 900 s. Le portail doit pouvoir connaître le rôle sans décoder le jeton lui-même.
- **Comment tester** :
  - suite complète : **217 passed, 2 skipped** ; PostgreSQL : 2 passed ;
  - `test_logout.py` (6 tests) :
    - après un logout, le même jeton reçoit 401 sur `/auth/me` et sur `/clients`, et un
      second logout reçoit 401 ;
    - un autre jeton du même utilisateur et le jeton d'un autre utilisateur restent valables ;
    - `/auth/me` renvoie exactement les 4 champs, avec les bonnes valeurs, sans hash ni jeton ;
    - un jeton expiré reçoit 401 sur `/auth/me` et sur `/auth/logout` ;
    - le nettoyage : les lignes expirées sont supprimées, une révocation encore valable est
      gardée ;
    - `staff_logout` est journalisé sans le jeton ni le `jti`, et la chaîne d'audit est
      valide ;
    - une table `revoked_tokens` vide ne bloque rien.
  - `test_rbac_http.py` :
    - le test de dérive a ses exceptions explicites ;
    - **nouveau** `test_drift_check_fails_on_a_new_unguarded_route` : une route fictive
      `/clients/export`, sans garde puis avec seulement `get_actor`, fait échouer la
      vérification ;
    - `/auth/me` et `/auth/logout` sont ajoutées aux tests 401 sans jeton et 401 pour un
      DAB signé ;
    - la matrice rôle × route donne 200 sur `/auth/me` puis `/auth/logout` pour l'agent, le
      superviseur, l'auditeur et l'admin.
  - **Migration sur `coder-pg`** : `upgrade head` (`0004_revoked_tokens`), puis
    `downgrade -1` (`0003_client_failures`), puis `upgrade head` : tout passe, la table et
    l'index sont créés. `alembic check` ne signale rien sur `revoked_tokens`. Il ne signale
    qu'une différence déjà présente avant ce groupe (`audit_events.sequence` nullable dans la
    migration 0002), sans lien avec G10 et non modifiée (les migrations 0001 et 0002 ne
    doivent pas être touchées).
  - **Parcours réel** (`DEMO_INITIAL_BALANCE=5000.00`) :
    - retrait accepté : 200 `"amount":"1000.00"` ;
    - `login auditor1` → 200 ;
    - `GET /auth/me` → 200
      `{"user_id":"c8e0…","username":"auditor1","role":"auditor","expires_at":"2026-12-08T19:48:16Z"}` ;
    - `POST /auth/logout` → 200 `{"status":"logged_out"}` ;
    - `GET /auth/me` avec le même jeton → 401 `Token is no longer valid` ; même résultat sur
      `/audit/events` et pour un second logout ;
    - second login → 200, et `/auth/me` avec ce nouveau jeton → 200 ;
    - en base : 1 ligne dans `revoked_tokens`, l'événement
      `staff_logout actor=<auditor1> detail=auditor`, et `/audit/integrity` → `valid:true`.
- **Commit suggéré** :
  ```
  fix(securite): add /auth/logout with token revocation and /auth/me (E3-6)
  ```
- **À valider par l'étudiant 3.** Pour l'étudiant 4 (frontend) : le portail appelle
  `GET /auth/me` au chargement pour connaître l'utilisateur et son rôle, et
  `POST /auth/logout` à la déconnexion. Ensuite, le jeton n'est plus accepté nulle part et
  doit être oublié côté navigateur.
- **Base existante** : appliquer la migration (`alembic upgrade head`) avant de lancer cette
  version.

---

## G11. E3-5 : signature du corps des requêtes DAB (NON CORRIGÉ)

- **Audit** : E3-5. La signature `X-ATM-Signature` ne couvre ni le corps ni la chaîne de
  requête : un corps modifié après signature est accepté sur `/auth/challenge`. Au débit,
  le montant reste protégé par `X-Transaction-Signature`.
- **Non corrigé.** Changer la chaîne canonique casserait tous les DAB tant que le signeur
  (`deploy/atm-signer/`, étudiant 4, phase 2) n'existe pas. Ce signeur doit être livré en
  même temps, avec la validation de l'utilisateur.
- **Correction attendue** : ajouter le SHA-256 hexadécimal du corps brut et la chaîne de
  requête à la chaîne canonique de `security/authentication/atm_auth.py`. Il faut mettre à
  jour en même temps le signeur, `docs/api.md`, `security/README.md` et
  `security/tests/test_documented_examples.py`.
- **À renvoyer à l'étudiant 3**, avec l'étudiant 4 pour le signeur.

---

## G12. E3-11, E3-10, E4-1 : textes signés documentés, `SECURITY_HMAC_KEY` réservée, `.env.example`, rapport 03

- **Audit** :
  - E3-11 : chaîne signée écrite avec `|` et règle des 2 décimales non documentée ;
  - E3-10 : `SECURITY_HMAC_KEY` exigée mais jamais utilisée ;
  - E4-1 : `SEED_ATM_ID` absente de `.env.example` ;
  - corrections factuelles du rapport de l'étudiant 3.
- **Fichiers modifiés** :
  - `docs/api.md`, `security/README.md` ;
  - `.env.example` ;
  - `docs/rapport/03_securite_conformite/README.md` ;
  - nouveau : `security/tests/test_documented_examples.py`.
- **Ce qui a changé** :
  - **Textes canoniques (E3-11)**. Une nouvelle section, « Textes canoniques signés par le
    DAB », a le même contenu dans `docs/api.md` et dans `security/README.md` :
    - requête : `atm_id\ntimestamp\nnonce\nMÉTHODE\nchemin`, signé directement en
      HMAC-SHA256 hexadécimal ;
    - transaction : `withdrawal` puis les champs triés `nom=valeur` séparés par `\n`. On
      calcule son SHA-256 hexadécimal, puis le HMAC-SHA256 hexadécimal de cette chaîne avec
      la clé du DAB. Le montant est **toujours à 2 décimales** : `300` signé donne
      `422 integrity_failure`, `300.00` donne 200 ;
    - un exemple complet : identifiants fixes, texte, empreinte `7a57f7ee…0e75e`,
      `X-Transaction-Signature` `681d1534…9fecc`, et un `X-ATM-Signature` `a0f43aa6…0723c`
      pour `POST /withdrawals/authorize`.

    Ces valeurs ont été **calculées avec le code** (`canonical_payload`,
    `transaction_digest`, `sign_digest`, `canonical_request`, `sign_request`), pas à la
    main. Dans `security/README.md`, la ligne de `atm_auth.py` n'écrit plus le séparateur
    `|`.
  - **`SECURITY_HMAC_KEY` (E3-10)**. Le grep le confirme : seule
    `security.config.security_hmac_key()` la lit, et aucun code de production n'appelle cette
    fonction. Il n'y a aucun contrôle au démarrage, donc elle n'est pas exigée. Elle est
    documentée comme « réservée, non utilisée actuellement » dans `.env.example`
    (commentaire) et dans `security/README.md`. La fonction et les `conftest.py` sont
    conservés.
  - **`.env.example` (E4-1)** :
    - `SEED_ATM_ID` est ajoutée, avec un commentaire : identifiant fixe du DAB de
      démonstration, à reprendre comme clé de `ATM_KEYS` ;
    - un récapitulatif des variables ajoutées par les groupes : `DEMO_INITIAL_BALANCE` (G2),
      `CORS_ORIGINS` (G6), `CLIENT_MAX_FAILED_VERIFICATIONS` et
      `CLIENT_FAILED_WINDOW_SECONDS` (G5), avec le 500 générique et les migrations 0003 et
      0004.

    - **retouche** : un commentaire, sans valeur, cite les anciens alias encore lus en repli
      par `security/config.py` : `TEMPLATE_ENCRYPTION_KEY` (seulement si
      `TEMPLATE_ENCRYPTION_KEYS` est vide) et `ACTIVE_TEMPLATE_KEY_VERSION` (seulement si
      `TEMPLATE_KEY_VERSION` est vide).

    Aucune valeur secrète : seuls des paramètres publics et des espaces réservés comme
    `CHOOSE_LOCAL_PASSWORD` et `REPLACE_WITH_BASE64_32_BYTES`.
  - **`docs/api.md`, section « Codes » (retouche)** : vérifiée dans le code.
    - 401 couvre aussi un compte du personnel inactif, un jeton révoqué et un DAB inconnu.
    - 403 précise « compte **bancaire** ou DAB inactif ».
    - La mention fausse « 404 DAB inconnu » est retirée : un DAB inconnu reçoit 401 (G9), et
      un DAB présent dans `ATM_KEYS` mais absent de la base reçoit 403.
    - `security/README.md` ne contenait pas l'affirmation « compte inactif → 403 ».
  - **Rapport de l'étudiant 3** (`docs/rapport/03_securite_conformite/README.md`) :
    corrections factuelles et minimales, sans réécriture. Chaque modification est listée
    ci-dessous ; les numéros de ligne sont ceux d'avant la modification.

    | Ligne(s) | Avant | Après | Source |
    |---|---|---|---|
    | 32 (M2) | chaîne `atm_id\|timestamp\|…` | `atm_id\ntimestamp\nnonce\nMÉTHODE\nchemin` (sauts de ligne), DAB inconnu et signature fausse : même erreur | E3-11, G9 |
    | 35 (M5) | « Traité (pas de révocation par `jti`) » | révocation par `jti` via `/auth/logout`, preuve `test_logout.py`, « Traité » | G10 |
    | 36 (M6) | preuve `test_rbac.py` (403 par rôle) | + `backend/app/tests/test_rbac_http.py` (403 HTTP par rôle et par route) | G8 |
    | 39 (M9) | 5 tentatives par compte | + quota par IP qui ne compte que les échecs, `429` + `Retry-After` | G7 |
    | 52 (Personnel) | JWT | + `/auth/me` et `/auth/logout` (révocation du `jti`) | G10 |
    | 53 (DAB) | chaîne avec `\|` | chaîne avec sauts de ligne ; même 401 pour un DAB inconnu ou une signature fausse | E3-11, G9 |
    | 61 | 5 tentatives par compte | + « le quota par IP ne compte que les échecs » | G7 |
    | 65-67 (§4) | « Trois rôles : agent, supervisor, admin » | quatre rôles avec `auditor` ; seul l'auditeur lit le journal ; l'admin n'a que `/metrics` ; routes branchées sur la matrice | G8 |
    | 93-94 (§6) | trois tentatives par défi | + au plus 3 échecs par client, puis `429 fallback_required` | G5 |
    | 188 (§12) | preuve `test_rbac.py` (403 par rôle) | + `test_rbac_http.py` | G8 |
    | 201 (§12) | « 16 routes » | « 19 chemins, 20 opérations », comptés dans `docs/openapi.json` actuel | G1, G10 |
    | 255-256 (§14) | « pas de liste par `jti` » | `/auth/logout` révoque le `jti` (table `revoked_tokens`) ; le jeton d'approbation reste réutilisable 120 s pour la même opération | G10 |
    | 272-273 (§15) | « 16 routes », codes d'erreur | « 19 chemins, 20 opérations », format unique `{"detail":{"code","message"}}` | G3, G10 |
    | 288 (§15) | `429`, `503 (clés absentes)` | `429` avec `fallback_required`, `503 security_misconfigured` sans nom de variable | G5, G9 |
    | 35 (M5), retouche | « compte inactif → 403 » | « compte inactif → 401 » : `get_actor` répond 401 « Staff account is not active » (vérifié dans `security_boundary.py`) | relecture G12 |
    | 191 (§12, DAB), retouche | « Implémenté et testé » | implémenté et testé pour l'identité, la méthode et le chemin ; **partiellement implémenté** pour l'intégrité de la requête (corps non signé, voir §14) | E3-5, relecture G12 |
    | §14, retouche | — | nouvelle limite connue « Signature de la requête DAB (E3-5) » : corps et chaîne de requête non signés ; montant protégé au débit par `X-Transaction-Signature` ; correction liée au signeur (phase 2) | E3-5, relecture G12 |

    **Non modifiée, seulement signalée** : la ligne 192 (§12, TLS) cite `deploy/` comme
    preuve alors que ce dossier n'existe pas encore. Il sera livré par l'utilisateur
    (étudiant 4) en phase 2 ; la ligne sera juste à ce moment-là.
- **Comment tester** :
  - `security/tests/test_documented_examples.py` (4 tests) :
    - le texte canonique, l'empreinte et les deux signatures sont recalculés avec le code ;
    - `"300"` signé donne une autre empreinte ;
    - chaque valeur apparaît mot pour mot dans `docs/api.md` et dans `security/README.md` ;
    - l'ancien séparateur `|` a disparu.
  - Suite complète : **221 passed, 2 skipped**. PostgreSQL : 2 passed. `docs/openapi.json` est
    inchangé.
- **Commit suggéré** (corrections de documentation et test d'exemple) :
  ```
  fix(securite): document ATM canonical strings and reserved SECURITY_HMAC_KEY (E3-11, E3-10)
  ```
  La consolidation de ce document et de `AUDIT.md` fait l'objet d'un commit séparé :
  ```
  docs: consolidate student 2/3 corrections and update audit status
  ```
- **À valider par l'étudiant 3** (documentation et rapport 03). L'étudiant 4 est concerné
  pour `.env.example`.

---

## Non corrigé (tableau final)

| Identifiant | Ce qui n'est pas fait | Raison | À renvoyer à |
|---|---|---|---|
| E3-5 (G11) | Signature du corps et de la chaîne de requête du DAB | Exige de mettre à jour en même temps le signeur `deploy/atm-signer/`, qui n'existe pas encore (phase 2, validation de l'utilisateur). Correction attendue : ajouter le SHA-256 du corps et la chaîne de requête à la chaîne canonique d'`atm_auth.py`, en même temps que le signeur. | Étudiant 3 (+ étudiant 4 pour le signeur) |
| E3-3 (G7) | Lecture de `X-Forwarded-For` dans le code | En-tête falsifiable : le lire permettrait de contourner le limiteur par IP. uvicorn doit être lancé avec `--proxy-headers --forwarded-allow-ips=<IP du proxy>` (documenté). | Étudiant 4 (configuration nginx/uvicorn) |
| E3-6 (G10) | Usage unique du jeton d'approbation superviseur | Hors du périmètre du groupe, à la demande du coordinateur. Le jeton reste réutilisable 120 s, mais seulement pour la **même** opération exacte. Le rejeu est neutralisé par l'idempotence du retrait de secours. | Étudiant 3 |
| E3-7 (G9) | Contrôle bloquant des clés au démarrage | Les tests et le développement doivent pouvoir importer l'application sans clés. Le refus a lieu à la première opération (503 `security_misconfigured`), et la variable est nommée dans le journal du serveur. | Étudiant 3 (décision) |
| E2-7 (G4), G9 | Réécriture des anciens événements d'audit : pseudonyme lié au client, ancien nom `withdrawal_withdrawal` | Journal en ajout seul, chaîné par HMAC : les réécrire casserait la chaîne. Recréer la base de démonstration si besoin. | — (information des étudiants 2 et 3) |
| E2-13 | `alembic check` signale `audit_events.sequence` (nullable) | Écart de la migration 0002, qui ne doit pas être modifiée. Il faudrait une migration dédiée (0005). | Étudiant 2 |
| E2-9 | Le délai de 120 s du défi couvre aussi le TOTP et le retrait | Hors de la liste des groupes ; à documenter ou à allonger. | Étudiant 2 |
| E2-10 | Solde et plafond contrôlés seulement au débit | Hors de la liste des groupes. | Étudiant 2 |
| E2-14 | Identifiants `VARCHAR(36)` au lieu d'`UUID`, pas de `CHECK (balance >= 0)` | Changement de schéma lourd, hors de la liste des groupes ; à justifier dans le rapport. | Étudiant 2 |
| E2-15 | Révocation qui vide les gabarits sans supprimer la ligne, CNIE révoquée non réenrôlable, `model_version` non mis à jour | Hors de la liste des groupes. | Étudiant 2 |
| E2-17 | `POST /identify` absent | Route facultative. | Étudiant 2 (à mentionner dans le rapport) |
| G7 (relecture) | Un compte **inactif** avec le **bon** mot de passe répond « Account is not active » | Révèle que le compte existe et que le mot de passe est juste. Comportement antérieur aux corrections : il faudrait répondre « Invalid credentials ». | Étudiant 3 |
| E3-13 (partie) | `actor_id` vide pour les événements émis par le DAB (`challenge_issued`, `verification_*`…) | Hors du périmètre demandé en G9 (seuls les messages d'erreur et le nom d'événement l'étaient). | Étudiant 3 |
| — | Montant dans le `detail` de `challenge_issued` (`<challenge_id>:<montant>`) | Convention du journal antérieure ; pas une donnée biométrique, mais une minimisation possible. | Étudiants 2 et 3 |
| — | Codes en majuscules (`TEMPLATE_INTEGRITY`, `SECRET_INTEGRITY`, `INVALID_IMAGE`…) à côté des codes en minuscules | Ils viennent tels quels de la biométrie (étudiant 1) et du chiffrement ; les renommer casserait le contrat. Documenté dans `docs/api.md`. | Étudiants 1 et 3 (décision) |
| E3-9 | TOTP : 5 essais par minute et par session, sans blocage, 429 non journalisé | Hors de la liste des groupes. | Étudiant 3 |
| E3-12 | `.p12` du DAB et CN du certificat | Périmètre de l'étudiant 4 (`deploy/`, phase 2). | Étudiant 4 |
| Rapport 03, ligne 192 | `deploy/` cité comme preuve TLS alors qu'il n'existe pas encore | Sera vrai quand l'étudiant 4 livrera `deploy/` (phase 2) ; ligne non modifiée. | Étudiant 4 (puis l'étudiant 3 relit) |
| G4 (E2-6) | Journalisation des refus levés hors des services (rôles séparés dans le routeur, approbation superviseur, authentification du DAB) | Hors du périmètre du groupe. | Étudiant 3 |
| G5 (E2-3) | Test PostgreSQL de `/verify` concurrents dans le dépôt | Il demanderait la biométrie et le chiffrement dans des threads ; vérifié à part par la relecture. | Étudiant 2 (facultatif) |
| G6 (E2-1) | Schéma OpenAPI des requêtes préalables CORS refusées (400 en texte brut) | Réponse standard de Starlette, lue seulement par le navigateur. | — |
| G6 (E2-1), G3 | Un **500 inattendu** revient **sans en-tête CORS** en développement multi-origine | Le gestionnaire des exceptions non prévues est exécuté par `ServerErrorMiddleware`, à l'extérieur de `CORSMiddleware` (comportement de Starlette) : le navigateur voit une erreur CORS au lieu du 500. Sans effet avec la même origine (nginx ou proxy de Vite). | Étudiant 4 (utiliser la même origine) ; étudiant 2 si besoin |
| E1-1 à E1-13 | Tout `biometrics/` (étudiant 1), listé seulement : E1-1 embedding 32×32 et détecteur non réel ; E1-2 pas d'erreur « plusieurs visages » ; E1-3 pas de minuties ; E1-4 clés obsolètes dans `metrics.json` ; E1-5 rapports et ROC obsolètes ; E1-6 `run_experiments.py` écrase `metrics.json` ; E1-7 association Olivetti/SOCOFing à préciser ; E1-8 évaluation synthétique ; E1-9 pas de chemin de modèle ; E1-10 démo sans `pip install -e .` ; E1-11 démo sans imposteur ; E1-12 image > 4096 px → mauvais code ; E1-13 normalisation inutilisée, dépendances non déclarées | `biometrics/` est hors du périmètre de ces corrections (interdiction d'y toucher). | Étudiant 1 |

---

## Ce que chaque étudiant doit relire

### Étudiant 2 (backend) : G1 à G6, plus les parties backend de G8 à G10

- **Fichiers clés** :
  - `backend/app/schemas/client.py`, `backend/app/routers/clients.py` (G1) ;
  - `backend/app/config.py`, `backend/app/services/enrollment_service.py` (G2, G5) ;
  - `backend/app/errors.py` (G3, G9) ;
  - `backend/app/services/withdrawal_service.py`, `fallback_service.py`,
    `lifecycle_service.py` (G4, G5, G9) ;
  - `backend/alembic/versions/0003_client_failed_verifications.py` (G5) et
    `0004_revoked_tokens.py` (G10) ;
  - `backend/app/cors.py`, `backend/app/schemas/withdrawal.py`,
    `backend/app/schemas/verification.py` (G6) ;
  - les routeurs branchés sur `require(permission)` (G8) ;
  - `backend/seed.py` (`auditor1`, G8).
- **Points de jugement** :
  - champs exposés dans la fiche client et pagination (G1) ;
  - 500 générique pour un `DEMO_INITIAL_BALANCE` invalide (G2, retouche G9) ;
  - table message → code et codes conservés en majuscules (G3) ;
  - convention `subject_id` = client et refus journalisés dans une transaction séparée
    (G4) ;
  - compteur par client, fenêtre, erreurs serveur non comptées, `Retry-After` (G5) ;
  - montants en chaînes à 2 décimales et CORS facultatif (G6) ;
  - nom `withdrawal_executed` (G9).

### Étudiant 3 (sécurité) : G7 à G12, plus les parties sécurité de G4 et G5

- **Fichiers clés** :
  - `security/rate_limiting/limiter.py` et `/auth/login` dans
    `backend/app/routers/auth.py` (G7, G9, G10) ;
  - `security/authorization/roles.py`, `permissions.py`,
    `backend/app/security_boundary.py` (G8, G9, G10) ;
  - `security/errors.py`, `security/authentication/atm_auth.py` (G9) ;
  - `backend/app/models/security.py` (`RevokedToken`, G10) ;
  - `security/README.md`, `docs/api.md`, `docs/rapport/03_securite_conformite/README.md`
    (G12).
- **Points de jugement** :
  - réservation puis remboursement du quota de connexion, et `X-Forwarded-For` non lu (G7) ;
  - matrice des quatre rôles : l'admin perd le journal ; liste d'exceptions du test de
    dérive (G8, G10) ;
  - code `security_misconfigured` conservé, message générique, pas de contrôle au
    démarrage (G9) ;
  - libellé TOTP = `client_id` (G9) ;
  - ordre des contrôles du DAB et HMAC factice (G9) ;
  - révocation en base, `expires_at` en ISO 8601 (G10) ;
  - E3-5 laissé ouvert (G11) ;
  - `SECURITY_HMAC_KEY` réservée (G12) ;
  - les 14 corrections du rapport 03 (G12).

### Étudiant 1 (biométrie)

Rien n'a été modifié dans `biometrics/`. Restent à traiter E1-1 à E1-13 (voir le tableau
« Non corrigé » et `AUDIT.md` §2).

---

## Pour l'étudiant 4 (frontend) : conséquences de toutes les corrections

- **Rôles** (G8) : `/auth/login` peut renvoyer `role = "auditor"`. Le journal (`/audit/*`)
  n'est lisible que par l'auditeur ; l'admin n'a que `/metrics`. Le seed crée `auditor1`.
- **Session** (G10) : appeler `GET /auth/me` au chargement pour connaître l'utilisateur et
  son rôle, et `POST /auth/logout` à la déconnexion. Ensuite, le jeton reçoit 401 partout
  et doit être oublié.
- **Erreurs** (G3) : une seule forme, `{"detail":{"code","message"}}`, et
  `{"detail":{"code":"validation_error","message","errors":[…]}}` pour les 422 de
  validation. Comparer `code`, jamais `message`.
- **Limite biométrique** (G5) : `429 {"code":"fallback_required"}` avec `Retry-After` sur
  `/auth/challenge` **et** sur `/verify`. Le DAB doit orienter le client vers l'agence.
- **Montants** (G6) : toujours des **chaînes à 2 décimales** dans les réponses (`"1000.00"`).
  Le DAB doit signer `amount=300.00` dans `X-Transaction-Signature` (G12, exemple dans
  `docs/api.md`).
- **CORS et 500** : en développement multi-origine (`CORS_ORIGINS`), un 500 inattendu
  revient **sans en-tête CORS**. Le navigateur affiche alors une erreur CORS au lieu du 500
  `internal_error` : regarder le journal du serveur. Avec la même origine, ce cas
  n'existe pas.
- **CORS** (G6) : facultatif, via `CORS_ORIGINS`. Avec la même origine (nginx ou proxy de
  Vite), rien à configurer. Les en-têtes `X-ATM-*` et `X-Transaction-Signature` ne sont
  **jamais** autorisés depuis le navigateur : ils doivent être produits par le signeur.
- **503** (G9) : `security_misconfigured`, message « Security service is not configured »
  (clés absentes) ; 500 `server_misconfigured`, message « Server misconfiguration »
  (réglage invalide). Afficher une erreur de service, pas une erreur de saisie.
- **DAB** (G9) : un identifiant inconnu et une signature fausse donnent tous deux 401
  « Invalid ATM authentication ».
- **TOTP** (G9) : le libellé du QR est le `client_id`, plus la CNIE.
- **Fiche client** (G1) : `account_id`, `template_id`, solde, plafond et historique paginé
  (`GET /clients/{id}/transactions`).
- **Démonstration** (G2) : `DEMO_INITIAL_BALANCE=5000.00` donne un solde fictif aux clients
  enrôlés depuis l'interface. `SEED_ATM_ID` doit être la clé utilisée dans `ATM_KEYS`
  (G12).
- **Base** : `alembic upgrade head` est **obligatoire** (migrations 0003 en G5 et 0004 en
  G10) avant de lancer le backend corrigé.
- **Événements** (G4, G9, G10) : `withdrawal_refused`, `withdrawal_executed` (l'ancien
  `withdrawal_withdrawal` reste dans une base existante) et `staff_logout`.
