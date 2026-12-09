# Projet biométrique multimodal

Prototype académique de retrait d'espèces **simulé** par visage et
empreinte digitale. Quatre livraisons cohabitent : `biometrics/` (étudiant 1),
`backend/` (étudiant 2), `security/` (étudiant 3, confiance numérique) et les
interfaces et l'intégration (étudiant 4) : `frontend/` (portail agence et DAB simulé,
React + Vite) et `deploy/` (signer du DAB, nginx TLS, Docker Compose).

Voir [backend/README.md](backend/README.md) pour installer le backend,
les migrations PostgreSQL et les tests. Contrat HTTP : [docs/api.md](docs/api.md).
Sécurité : [security/README.md](security/README.md) et
[docs/rapport/03_securite_conformite/README.md](docs/rapport/03_securite_conformite/README.md).

Depuis `v0.3-securite`, l'enrôlement et les retraits exigent une identité
authentifiée (JWT du personnel, DAB signé), les gabarits sont chiffrés en
AES-256-GCM et les retraits à risque demandent un TOTP. Sans clés configurées
dans l'environnement, les routes protégées **refusent** de fonctionner.

Ne jamais utiliser de données biométriques réelles : le détecteur et les
seuils restent des démonstrateurs, sans contrôle de vivacité.

## Démarrage avec Docker Compose

Démonstration locale **entièrement fictive** : clients, comptes, soldes et retraits sont
inventés, la biométrie est **synthétique** (descripteurs de pixels, aucun modèle appris ; la
pile ne télécharge aucun jeu de données), les certificats sont des **certificats de test**.
`scripts/download_datasets.py` peut télécharger Olivetti et SOCOFing pour les expériences de
l'étudiant 1 (hors pile Compose), et `biometrics/evaluation/results/metrics.json` contient
encore, sous la clé `legacy_single_modality_olivetti_socofing` (obsolète, non servie par
`GET /metrics`), d'anciens résultats Olivetti/SOCOFing à côté des résultats synthétiques (voir
`biometrics/evaluation/results/README.md`). Ce n'est pas un
déploiement de production et aucune conformité réglementaire n'est revendiquée.

### Prérequis

Docker (testé avec Docker 29 et Compose v5), `openssl` et `curl`. Pour le script de fumée et
les tests Python, un environnement `.venv` à la racine du dépôt (Python 3.12) :

```bash
docker --version && docker compose version && openssl version
python3 -m venv .venv
.venv/bin/python -m pip install -r biometrics/requirements.txt -r backend/requirements.txt -r security/requirements.txt
.venv/bin/python -m pip install -e .
```

### Configuration, secrets et certificats de test

Depuis la racine du dépôt :

```bash
deploy/gen-env.sh                       # crée .env (mode 600, ignoré par git), secrets aléatoires non affichés
deploy/gen-env.sh --show-demo-credentials   # (autre option) affiche le mot de passe FICTIF du personnel
deploy/nginx/gen-certs.sh               # certificats de test dans deploy/nginx/certs/ (ignorés par git)
```

`deploy/gen-env.sh` refuse d'écraser un `.env` existant ; `--force` le remplace (tous les
secrets changent : réinitialiser aussi la base avec `docker compose down -v`). Le modèle des
variables est `.env.example` (espaces réservés, aucun secret). Si `.env` ou les certificats
manquent, `docker compose` s'arrête avec un message explicite.

### Construction et démarrage

```bash
docker compose config --quiet           # validation statique (n'affichez pas `docker compose config` : il montre les secrets)
docker compose build
docker compose up -d
docker compose ps                       # db, backend, atm-signer, nginx : healthy ; migrate : Exited (0)
```

Interfaces (le navigateur doit approuver `deploy/nginx/certs/ca.crt`, voir « Dépannage ») :

- Portail agence : <https://localhost:8443/agency/>
- DAB simulé : <https://localhost:8443/atm/>
- HTTP <http://localhost:8081/> redirige (301) vers HTTPS.

Seul nginx est publié sur l'hôte (127.0.0.1:8443 et 127.0.0.1:8081 ; `BIND_ADDR`,
`PUBLIC_HTTPS_PORT`, `PUBLIC_HTTP_PORT` et `PUBLIC_HOST` dans `.env`). PostgreSQL, le backend et
le signer ne sont pas publiés.

**Comptes fictifs de démonstration** (créés par `backend/seed.py`) : `agent1`, `supervisor1`,
`auditor1`, `admin1`. Ils partagent un mot de passe de test, valeur de `SEED_STAFF_PASSWORD`
dans `.env` (lisible avec `grep ^SEED_STAFF_PASSWORD= .env`). Les clients se créent par
l'enrôlement du portail (solde initial fictif `DEMO_INITIAL_BALANCE`, 5000.00 DH).

### Architecture et réseaux

| Service | Rôle | Réseaux | Publié |
|---|---|---|---|
| `db` | PostgreSQL 16 (volume nommé `atmdemo_pgdata`, base `atm` dédiée à la démonstration) | `db-net` | non |
| `migrate` | `alembic upgrade head` puis seed, une fois, puis s'arrête | `db-net` | non |
| `backend` | FastAPI, Uvicorn `--workers 1 --proxy-headers --forwarded-allow-ips=<IP fixe de nginx>` | `internal`, `db-net` | non |
| `atm-signer` | signe les requêtes du DAB (secret HMAC côté serveur) | `internal` | non |
| `nginx` | TLS, deux frontends compilés, routage `/api/` (IP fixe `NGINX_IP`, 172.28.10.10 par défaut) | `edge`, `internal` | 8443, 8081 |

`internal` et `db-net` sont des réseaux Docker `internal: true` (pas d'accès Internet, pas de
publication) : nginx et le signer n'atteignent pas PostgreSQL. Chaque service ne reçoit que ses
variables d'environnement (pas de `env_file`).

### Migrations et données fictives

Le service `migrate` applique les migrations Alembic 0001 à 0004 à chaque `docker compose up`
(idempotent) puis, **au premier démarrage seulement**, exécute `backend/seed.py` (DAB
fictif et comptes du personnel). Pour relancer à la main :

```bash
docker compose run --rm migrate                         # migrations ; seed ignoré si déjà fait
docker compose run --rm -e SEED_MODE=always migrate     # re-semer
docker compose exec db psql -U atm -d atm -c 'select * from alembic_version'
```

Note : en mode `first` (défaut), si le DAB `DEMO-ATM` existe déjà le seed est sauté ; un nouveau `SEED_STAFF_PASSWORD` n'est donc pas appliqué aux comptes existants.

Attention : `SEED_MODE=always` remet **tous** les comptes `DEMO-*` (y compris ceux créés par
enrôlement) à 5000.00 DH avec un plafond de 2000.00 DH. Relancer le seed ne crée aucun doublon
(DAB et personnel existants sont conservés ; le mot de passe d'un compte existant n'est pas
modifié). Les migrations utilisent Alembic, jamais `create_all`.

### Tests

```bash
# Tests unitaires des étudiants (hors Docker)
PYTHONDONTWRITEBYTECODE=1 .venv/bin/python -m pytest -q -p no:cacheprovider security/tests backend/app/tests biometrics/tests
# Frontends et signer
(cd frontend/agency-portal && npm ci && npm test)
(cd frontend/atm-interface && npm ci && npm test)
(cd deploy/atm-signer && npm test)
# Fumée de la pile Compose (pile démarrée) : HTTPS, parcours complet, refus, 429, secours,
# audit, isolation réseau, X-Forwarded-For forgé ; code de retour non nul au premier échec
deploy/compose-smoke.sh
# Routage nginx seul (démarre ses propres conteneurs lot3-*, ports 8081/8443 : arrêter la pile
# Compose avant ; voir deploy/nginx/README.md pour les variables requises)
deploy/nginx/test_routing.sh
```

### Journaux, arrêt et réinitialisation

```bash
docker compose logs -f backend nginx    # journaux (aucun secret n'y est écrit)
docker compose restart                  # redémarrage, données conservées
docker compose down                     # arrêt, volume (données) conservé
docker compose up -d                    # redémarrage, mêmes données, seed non rejoué
docker compose -p atmdemo down -v       # RÉINITIALISATION : supprime les conteneurs, réseaux ET le volume du projet
docker compose up -d                    # base vierge : migrate rejoue migrations et seed
```

N'utilisez aucune commande de nettoyage global de Docker : `-p atmdemo` limite l'action à ce
projet. Après avoir recréé le seul service `backend` (`docker compose up -d` après un
changement de configuration), exécutez `docker compose restart nginx` : nginx résout `backend`
une seule fois au démarrage.

### Reproductibilité et limites connues

- Images épinglées par digest (`postgres:16`, `python:3.12-slim`, `node:22-alpine`,
  `nginx:1.30-alpine`). Les dépendances d'exécution du backend sont épinglées exactement dans
  `deploy/backend/requirements.lock.txt` (`backend/requirements.txt`, non modifié, ne donne que
  des bornes) ; Pillow est en 11.3.0 dans l'image alors que la suite locale utilise la version
  de `.venv`.
- Liens nginx, signer et backend en HTTP clair sur des réseaux Docker internes (pas de TLS de
  bout en bout, pas de mTLS). Le conteneur nginx démarre son processus maître en root avec
  quatre capacités (CHOWN, SETUID, SETGID, DAC_READ_SEARCH).
- Derrière Docker, l'adresse cliente vue par nginx est celle de la passerelle du réseau `edge`
  (par exemple 172.28.11.1) : les limiteurs par IP regroupent donc tous les postes de l'hôte.
- Non vérifié : navigateur réel, Windows, macOS, exécution de longue durée.

### Dépannage

- **Certificat non approuvé par le navigateur** : certificat de test. Importez
  `deploy/nginx/certs/ca.crt` comme autorité de confiance, ou acceptez l'avertissement pour
  cette seule session ; avec curl : `curl --cacert deploy/nginx/certs/ca.crt https://localhost:8443/agency/`.
- **Port occupé** (`address already in use`) : changez `PUBLIC_HTTPS_PORT` / `PUBLIC_HTTP_PORT`
  dans `.env` puis `docker compose up -d` ; la redirection suit le port choisi.
- **`migrate` en échec** : `docker compose logs migrate`. Cause fréquente après `deploy/gen-env.sh
  --force` : le DAB fictif existant a un autre identifiant ; réinitialisez avec
  `docker compose -p atmdemo down -v`.
- **Défi expiré (120 s)** : le défi du retrait dure 120 secondes ; recommencez le parcours.
- **Limiteur de connexion nginx** : 30 requêtes par minute (rafale 10) sur `/api/auth/login` ;
  un 429 `rate_limited` disparaît après quelques secondes. Le backend limite aussi à 5 échecs
  par compte.
- **429 `fallback_required`** : trois refus biométriques d'un client ; le retrait de secours en
  agence (avec approbation d'un superviseur) reste possible.
