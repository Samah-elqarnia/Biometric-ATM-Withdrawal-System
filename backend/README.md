# Backend simulé — Étudiant 2

Python/FastAPI + SQLAlchemy/PostgreSQL. L'API bancaire utilise **uniquement**
`biometrics.api` pour la biométrie. Aucun retrait réel n'est possible.

## État / garde-fous

Le backend est une livraison **fonctionnelle sur données fictives et tests**,
pas une application publique. Depuis `v0.3-securite`, la couche de sécurité de
l'étudiant 3 est intégrée : JWT HS256 pour le personnel (`/auth/login`),
signature HMAC des requêtes DAB, RBAC `agent/supervisor/auditor/admin`, gabarits
chiffrés AES-256-GCM avec clé versionnée, TOTP pour les retraits à risque,
transaction signée et journal d'audit chaîné HMAC. `GET /auth/me` donne au portail
l'utilisateur connecté et son rôle ; `POST /auth/logout` révoque le jeton (table
`revoked_tokens`, migration `0004`). Rôles et routes : voir le tableau de
`security/README.md` et de `docs/api.md`. Aucune opération protégée
ne retombe sur un mode non protégé : sans clé ou sans preuve, la réponse est
401/403/503, jamais une autorisation.

Le mode « gabarits en clair » (`ALLOW_INSECURE_TEST_CIPHER`) a été supprimé.
Les clés (JWT, HMAC, AES, secrets DAB) viennent exclusivement de
l'environnement — voir `.env.example` et `security/README.md`. Les tests
utilisent des clés jetables et exercent le chiffrement réel.

`/auth/challenge` vérifie l'identité du DAB avant d'émettre un défi (durée,
statut, liaison à la transaction, 3 essais). Une session qui exige le TOTP ne
peut pas débiter avant `/auth/totp/verify`. Le secours exige une approbation
superviseur distincte, liée à l'opération exacte. Le rapport de sécurité est
dans `docs/rapport/03_securite_conformite/README.md`.

## Installer et tester

Depuis la racine du dépôt :

```bash
python -m pip install -r biometrics/requirements.txt -r backend/requirements.txt -r security/requirements.txt
python -m pip install -e .
python -m pytest -q security/tests backend/app/tests biometrics/tests
```

La suite API utilise SQLite en mémoire, des captures **synthétiques** et des
remplacements de dépendances *uniquement dans les tests*. Elle couvre
enrôlement, doublons, erreurs d'image, refus d'une modalité, 3 essais,
expiration, liaison du montant, solde, plafond, rejeu, suspension, révocation,
mise à jour et secours. L'essai PostgreSQL de concurrence est marqué `skip`
si `TEST_DATABASE_URL` n'est pas défini.

## CORS (facultatif)

Par défaut, aucun CORS : les portails sont servis sur la même origine que l'API
(nginx, proxy Vite). `CORS_ORIGINS` (liste séparée par des virgules, jamais `*`)
active `CORSMiddleware` pour ces origines seulement : méthodes GET/POST/PUT/DELETE,
en-têtes `Authorization`, `Content-Type`, `X-Supervisor-Approval`, `Retry-After`
exposé, sans cookies. Les en-têtes du DAB (`X-ATM-*`, `X-Transaction-Signature`)
ne sont jamais autorisés : un navigateur ne signe jamais en tant que DAB.
Un 500 inattendu (`internal_error`) revient **sans** `Access-Control-Allow-Origin`
(`ServerErrorMiddleware` est à l'extérieur de CORS) : en développement multi-origine,
le navigateur affiche alors une erreur CORS. Le déploiement nginx, en même origine,
n'est pas concerné.

## Derrière un proxy (nginx)

Derrière nginx (ou tout proxy), lancer uvicorn avec
`--proxy-headers --forwarded-allow-ips=<IP du proxy>` pour que `request.client.host`
soit l'IP réelle du poste ; sinon toute l'agence partage l'IP du proxy pour le
limiteur par IP. Ne jamais mettre `--forwarded-allow-ips='*'` : `X-Forwarded-For`
est falsifiable par le client. Le code ne lit pas cet en-tête lui-même.
Exemple : `uvicorn backend.app.main:app --host 0.0.0.0 --port 8000 --proxy-headers
--forwarded-allow-ips=172.18.0.10`. Connexions du personnel : 5 échecs par compte et
20 par IP par fenêtre ; chaque tentative réserve une unité avant Argon2 et un succès
rembourse la sienne (les succès ne consomment donc rien, les échecs d'une IP ne sont
jamais effacés) ; le 429 porte `Retry-After`.

## PostgreSQL (base locale fictive uniquement)

Créer une base PostgreSQL locale et fournir `DATABASE_URL` (cf. `.env.example`).
Les valeurs dans les commandes ci-dessous sont **des exemples de test**, pas
des identifiants à déployer :

```bash
alembic -c backend/alembic.ini upgrade head
python -m backend.seed
python -m uvicorn backend.app.main:app --host 127.0.0.1 --port 8000
```

La base est migrée par `alembic/versions/0001_initial.py`, puis
`0002_security.py` (second facteur de session, ordre d'audit), puis
`0003_client_failed_verifications.py` (compteur d'échecs biométriques par client), puis `0005_persistent_security_state.py`
(nonces DAB et compteurs de limitation en base : ils survivent à un redémarrage ; `STATE_STORE=memory`
les garde en mémoire, réservé aux tests). Appliquer `alembic upgrade head` avant de démarrer.
Après `CLIENT_MAX_FAILED_VERIFICATIONS` échecs (3 par défaut) depuis le dernier
succès, `/auth/challenge` répond `429 fallback_required` avec `Retry-After` ; le
blocage se lève `CLIENT_FAILED_WINDOW_SECONDS` (900 s) après le dernier échec, ou
à la réactivation du compte par un superviseur ; le secours en agence reste possible.
Après chaque enrôlement fictif, `backend.seed` place les comptes `DEMO-*` à 5000 DH et un
plafond à 2000 DH ; il crée aussi un DAB fictif **sans aucun secret**.
Répéter le seed réinitialise les soldes fictifs : ne jamais le lancer sur une
base réelle. Avec `SEED_STAFF_PASSWORD` (12 caractères minimum), le seed crée
aussi `agent1`, `supervisor1`, `auditor1` (lecture du journal d'audit) et `admin1`
(métriques uniquement) avec des mots de passe hachés en Argon2id ; relancer le
seed ne recrée pas un compte existant. `DEMO_INITIAL_BALANCE` (défaut `0.00`, solde **fictif**, démonstration
uniquement) fixe le solde initial des comptes créés à l'enrôlement : avec
`DEMO_INITIAL_BALANCE=5000.00`, il n'est plus nécessaire de relancer le seed
après chaque enrôlement (une valeur invalide fait échouer `/enroll` en 500).
Le parcours reproductible temporaire est la suite de tests HTTP
(`backend/app/tests/test_security_flow.py`), pas un serveur ouvert.

Pour l'essai de verrouillage de ligne sur PostgreSQL (DB jetable) :

```bash
TEST_DATABASE_URL=postgresql+psycopg://... python -m pytest -q backend/app/tests/test_postgres_concurrency.py
```

Ce test crée un schéma PostgreSQL dédié, exécute deux autorisations
concurrentes et exige un seul débit, puis supprime **son propre** schéma.
SQLite ne remplace pas cet essai : `SELECT ... FOR UPDATE` y est ignoré.

Contrats HTTP et codes d'erreur : `docs/api.md`. Le suivi des exigences du
document source et les limites sont dans
`docs/rapport/02_cas_usage_architecture/README.md`.
