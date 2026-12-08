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
  python -m pytest -q backend/app/tests/test_postgres_concurrency.py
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
