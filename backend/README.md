# Backend simulé — Étudiant 2

Python/FastAPI + SQLAlchemy/PostgreSQL. L'API bancaire utilise **uniquement**
`biometrics.api` pour la biométrie. Aucun retrait réel n'est possible.

## État / garde-fous

Le backend est une livraison **fonctionnelle sur données fictives et tests**,
pas une application publique. Les dépendances dans
`app/security_boundary.py` refusent **toutes** les opérations protégées (503)
tant que l'étudiant 3 n'a pas intégré JWT/RBAC et l'identité du DAB (mTLS ou
requêtes signées). Ne pas remplacer ces dépendances par des en-têtes HTTP
déclaratifs ou par un secret dans React. Le mode de test
`ALLOW_INSECURE_TEST_CIPHER=1` conserve des gabarits **non chiffrés** : il est
réservé à une base jetable contenant uniquement des images synthétiques. Par
défaut il est désactivé et l'enrôlement refuse de démarrer. L'étudiant 3 doit
remplacer `TemplateCipher` par AES-256-GCM, ajouter un nonce par chiffrement et
la gestion externe/versionnée de la clé avant toute donnée réelle.

`/auth/challenge` est un squelette métier (durée, statut, liaison à la
transaction et 3 essais). L'authentification du DAB est encore bloquée. Le
TOTP et son QR code ne sont **pas** implémentés : une session qui l'exige ne
peut pas débiter. Le secours exige une approbation superviseur distincte qui
reste bloquée jusqu'à l'intégration de la sécurité. `audit_events` est un
schéma d'événements ; son chaînage HMAC est réservé à l'étudiant 3.

## Installer et tester

Depuis la racine du dépôt :

```bash
python -m pip install -r biometrics/requirements.txt -r backend/requirements.txt
python -m pip install -e .
python -m pytest -q biometrics/tests backend/app/tests
```

La suite API utilise SQLite en mémoire, des captures **synthétiques** et des
remplacements de dépendances *uniquement dans les tests*. Elle couvre
enrôlement, doublons, erreurs d'image, refus d'une modalité, 3 essais,
expiration, liaison du montant, solde, plafond, rejeu, suspension, révocation,
mise à jour et secours. L'essai PostgreSQL de concurrence est marqué `skip`
si `TEST_DATABASE_URL` n'est pas défini.

## PostgreSQL (base locale fictive uniquement)

Créer une base PostgreSQL locale et fournir `DATABASE_URL` (cf. `.env.example`).
Les valeurs dans les commandes ci-dessous sont **des exemples de test**, pas
des identifiants à déployer :

```bash
alembic -c backend/alembic.ini upgrade head
python -m backend.seed
python -m uvicorn backend.app.main:app --host 127.0.0.1 --port 8000
```

La base est migrée par `alembic/versions/0001_initial.py`. Après chaque
enrôlement fictif, `backend.seed` place les comptes `DEMO-*` à 5000 DH et un
plafond à 2000 DH ; il crée aussi un DAB fictif **sans aucun secret**.
Répéter le seed réinitialise les soldes fictifs : ne jamais le lancer sur une
base réelle. Sans l'intégration de l'étudiant 3, ces routes répondent 503
même si la base est prête. Le parcours reproductible temporaire est la suite
de tests HTTP, pas un serveur ouvert.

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
