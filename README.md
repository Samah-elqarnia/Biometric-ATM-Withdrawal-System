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
inventés, la biométrie est **synthétique** (descripteur LBP+HOG, aucun modèle appris ; la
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
deploy/nginx/gen-certs.sh               # certificats de test dans deploy/nginx/certs/ (ignorés par git) ;
                                        # appelle aussi deploy/gen-internal-certs.sh
deploy/gen-internal-certs.sh            # TLS interne : AC de test + un certificat par service dans
                                        # deploy/internal-certs/ (ignoré par git, idempotent, n'écrase rien)
```

`deploy/gen-env.sh` appelle aussi `deploy/gen-internal-certs.sh` après avoir créé `.env`. Avec un `.env`
déjà présent (le script refuse alors de le toucher), lancez simplement `deploy/gen-internal-certs.sh` :
`docker compose` s'arrête sinon, car `tls-init` et nginx montent `deploy/internal-certs/`.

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

Seul nginx est publié sur l'hôte ; PostgreSQL, le backend et le signer ne le sont pas.

| Port hôte (défaut) | Rôle | Variable `.env` | Liaison |
|---|---|---|---|
| 8443 | HTTPS public (portail, DAB simulé, `/api/`) | `PUBLIC_HTTPS_PORT` | `BIND_ADDR` (127.0.0.1) |
| 8081 | HTTP, redirection 301 vers HTTPS | `PUBLIC_HTTP_PORT` | `BIND_ADDR` (127.0.0.1) |
| 8444 | listener mTLS des DAB (certificat client obligatoire, quatre routes DAB seulement) | `MTLS_PORT` | toujours 127.0.0.1 |

Exemple mTLS (certificats de test de `deploy/nginx/gen-mtls-certs.sh`) :
`curl --cacert deploy/nginx/certs/ca.crt --cert deploy/nginx/certs-client/client.crt --key deploy/nginx/certs-client/client.key -X POST ... https://localhost:8444/api/atm/auth/challenge`.

**Comptes fictifs de démonstration** (créés par `backend/seed.py`) : `agent1`, `supervisor1`,
`auditor1`, `admin1`. Ils partagent un mot de passe de test, valeur de `SEED_STAFF_PASSWORD`
dans `.env` (lisible avec `grep ^SEED_STAFF_PASSWORD= .env`). Les clients se créent par
l'enrôlement du portail (solde initial fictif `DEMO_INITIAL_BALANCE`, 5000.00 DH).

### Architecture et réseaux

| Service | Rôle | Réseaux | Publié |
|---|---|---|---|
| `tls-init` | copie les clés TLS internes vers des volumes (propriétaire du service, mode 600), une fois, sans réseau | aucun | non |
| `db` | PostgreSQL 16, TLS obligatoire (volume nommé `atmdemo_pgdata`, base `atm` dédiée à la démonstration) | `db-net` | non |
| `migrate` | `alembic upgrade head` puis seed, une fois, puis s'arrête (connexion `verify-full`) | `db-net` | non |
| `backend` | FastAPI, Uvicorn `--workers 1 --proxy-headers --forwarded-allow-ips=<IP fixe de nginx>` | `internal`, `db-net` | non |
| `atm-signer` | signe les requêtes du DAB (secret HMAC côté serveur) | `internal` | non |
| `nginx` | TLS, deux frontends compilés, routage `/api/` (IP fixe `NGINX_IP`, 172.28.10.10 par défaut) | `edge`, `internal` | 8443, 8081 |

`internal` et `db-net` sont des réseaux Docker `internal: true` (pas d'accès Internet, pas de
publication) : nginx et le signer n'atteignent pas PostgreSQL. Chaque service ne reçoit que ses
variables d'environnement (pas de `env_file`).

### Migrations et données fictives

Le service `migrate` applique les migrations Alembic 0001 à 0005 (la 0005 rend persistants les nonces
du DAB et les compteurs de limitation) à chaque `docker compose up`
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
# Tests unitaires des étudiants (hors Docker) : 370 réussis, 2 ignorés (PostgreSQL absent)
PYTHONDONTWRITEBYTECODE=1 .venv/bin/python -m pytest -q -p no:cacheprovider security/tests backend/app/tests biometrics/tests
# Frontends et signer
(cd frontend/agency-portal && npm ci && npm test)   # 164 tests
(cd frontend/atm-interface && npm ci && npm test)   # 225 tests
(cd deploy/atm-signer && npm test)                  # 13 tests
# Fumée de la pile Compose (pile démarrée) : HTTPS, parcours complet, refus, 429, secours,
# audit, isolation réseau, X-Forwarded-For forgé ; images SMOKE_* fournies par l'opérateur
# (voir ci-dessous) ; code de retour non nul au premier échec (102 contrôles)
deploy/compose-smoke.sh
# Routage nginx seul (démarre ses propres conteneurs lot3-*, ports 8081/8443/9080/9081/9443/9444 : arrêter la
# pile Compose avant ; backend/signer de l'hôte sur 8000/8080 derrière un relais TLS jetable ;
# voir deploy/nginx/README.md pour les variables requises ; 292 contrôles)
deploy/nginx/test_routing.sh
```

Le script de fumée attend huit chemins de fichiers locaux : `SMOKE_A_ENR_FACE`,
`SMOKE_A_ENR_FP`, `SMOKE_A_VER_FACE`, `SMOKE_A_VER_FP`, `SMOKE_B_ENR_FACE`,
`SMOKE_B_ENR_FP`, `SMOKE_BAD_FACE`, `SMOKE_BAD_FP`. La paire A_VER doit correspondre
à A_ENR ; BAD doit venir d'une autre identité. Le script ne crée aucune image.

### Tests de bout en bout (e2e)

Projet Playwright (Chromium headless) dans `e2e/`, hors CI par défaut. Il pilote le portail agence et
le DAB sur la **pile Compose réelle** (HTTPS) pour 8 tests : connexion agent, création de client
avec consentement, enrôlement visage + empreinte, retrait DAB réussi, échec biométrique puis
« Rendez-vous à l'agence » (et secours avec approbation du superviseur), révocation / suppression par
le superviseur. Les images de visage et d'empreinte sont fournies explicitement au lancement ;
les tests e2e ne génèrent pas de captures.

Prérequis : pile démarrée et saine (`deploy/gen-env.sh`, `docker compose up -d --build`, pile neuve de
préférence), Node 20+, et des images de test autorisées fournies par l'opérateur. Les comptes fictifs
(`agent1`, `supervisor1`) partagent le mot de passe de
`SEED_STAFF_PASSWORD`, lu à l'exécution dans `.env` (ou dans `E2E_STAFF_PASSWORD`) : il n'est ni
affiché ni écrit.

```bash
cd e2e
npm ci                          # Playwright 1.65.2 exact (licence Apache-2.0)
npx playwright install chromium # navigateur, hors dépôt (~/.cache/ms-playwright)
npx playwright test             # 8 tests, environ 15 s
```

Pour les parcours biométriques (S3 à S6), définir huit chemins vers des fichiers image locaux :
`E2E_A_ENROLL_FACE`, `E2E_A_ENROLL_FINGERPRINT`, `E2E_A_VERIFY_FACE`,
`E2E_A_VERIFY_FINGERPRINT`, `E2E_B_ENROLL_FACE`, `E2E_B_ENROLL_FINGERPRINT`,
`E2E_OTHER_FACE`, `E2E_OTHER_FINGERPRINT`. Les images de vérification A doivent
correspondre au client A ; les images OTHER doivent appartenir à une autre identité.
Les fichiers restent locaux et ne sont pas ajoutés au dépôt. Sans ces chemins, S1 et S2
restent exécutables séparément ; S3 à S6 dépendent des images et des clients enrôlés.

Variables : `E2E_BASE_URL` (défaut `https://<PUBLIC_HOST>:<PUBLIC_HTTPS_PORT>` lus dans `.env`),
`E2E_ENV_FILE`, `E2E_STAFF_PASSWORD`, `E2E_SHOT_DIR` (défaut `docs/captures/`, une
capture `e2e_*.png` par étape clé). Limites : le certificat de TEST n'est pas approuvé par Chromium
(`ignoreHTTPSErrors`, pile locale uniquement) ; les tests créent des clients `E2E-...` et débitent leurs
comptes fictifs (à lancer sur une base jetable) ; la liste des clients est parcourue page par page
(20 par page) pour retrouver la fiche ; le retrait avec TOTP, l'audit et l'expiration de session ne
sont pas couverts côté navigateur.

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
- TLS interne (R-101 / S-052), avec une AC de TEST (`deploy/gen-internal-certs.sh`, clé de l'AC
  détruite après émission, certificats avec pour SAN le nom de service) : nginx -> signer,
  nginx -> backend (routes du personnel), signer -> backend et backend/migrate -> PostgreSQL sont
  chiffrés ET vérifiés (chaîne et nom : `proxy_ssl_verify on`, vérification TLS de Node,
  `sslmode=verify-full`). PostgreSQL refuse toute connexion réseau sans TLS (`pg_hba.conf` : uniquement
  `hostssl`) **et** sans certificat client (`clientcert=verify-ca`). Les liens sont donc **mutuels**
  (mTLS interne) : nginx et le signer presentent leur certificat client au backend, le signer et le
  backend/`migrate` le leur a PostgreSQL ; uvicorn et le signer le rendent obligatoire
  (`--ssl-cert-reqs 2`, `requestCert`). Les clés sont montées en lecture seule, une par service ;
  elles ne sont pas versionnées.
  Reste en HTTP : uniquement le port 80 de nginx (redirection vers HTTPS). La sonde de santé de nginx
  vérifie le certificat : `curl --cacert /etc/nginx/certs/ca.crt https://127.0.0.1/healthz` (le wget de
  BusyBox n'a pas d'option d'AC, d'où `curl` dans l'image). AC de test non révocable, sans rotation ;
  les clés transitent par un volume Docker lisible par root sur l'hôte. Le mTLS externe (8444) est
  celui des DAB. Le conteneur nginx démarre son processus maître en root avec
  quatre capacités (CHOWN, SETUID, SETGID, DAC_READ_SEARCH).
- Derrière Docker, l'adresse cliente vue par nginx est celle de la passerelle du réseau `edge`
  (par exemple 172.28.11.1) : les limiteurs par IP regroupent donc tous les postes de l'hôte.
- Limites déclarées : biométrie **synthétique** (aucun modèle appris, aucune donnée réelle) ; PKI de
  **test** seulement (pas de révocation, pas de rotation, pas de PKI de production) ; l'IP cliente vue
  par le backend est celle de la passerelle Docker (et celle du signer pour les routes DAB). Le point
  biométrique S-014
  reste ouvert ; R-036, R-037, R-057 et S-050 sont traités au lot L1 (détection de visage opt-in,
  descripteur LBP+HOG ; voir `AUDIT.md` et `biometrics/README.md`).
- Ajouts de la branche `feature/exigences-completes` : `GET /admin/status` (rôle `admin`, R-095),
  signature du corps du DAB par `X-ATM-Signature` (E3-5), nonces et limiteurs persistants (migration
  `0005`), `POST /identify` (désactivée par défaut, superviseur, S-039 / R-081), listener mTLS
  `127.0.0.1:8444`, TLS interne, `react-router-dom` 7.18.7, tests e2e Playwright (R-161).
- Non vérifié : Windows, macOS, exécution de longue durée ; les e2e Playwright ne sont pas dans la CI.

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
