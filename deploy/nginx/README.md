# nginx et TLS (Lot 3)

Point d'entree public unique du prototype (donnees fictives). nginx sert les deux
applications compilees, termine le TLS et route l'API. Aucun CORS : les portails et
l'API partagent la meme origine HTTPS.

| Chemin public | Cible | Remarque |
|---|---|---|
| `/` | redirection 302 vers `/agency/` | |
| `/agency/`, `/atm/` | fichiers statiques des builds Vite (`/usr/share/nginx/html/agency`, `/atm`) | repli `try_files $uri /<app>/index.html` pour recharger une route React |
| `/api/...` (liste blanche) | backend FastAPI `backend:8000`, prefixe `/api` retire | routes du personnel |
| `/api/atm/auth/challenge`, `/verify`, `/auth/totp/verify`, `/withdrawals/authorize` | ATM signer `atm-signer:8080`, prefixe `/api/atm` retire | `POST` seulement ; query string transmise et signee |
| `/healthz` | reponse `200 ok` locale | sonde pour le Lot 4 |

## Fichiers

- `nginx.conf` : configuration complete (routes, TLS, limites, journaux).
- `conf/security-headers.conf` : CSP et en-tetes de securite (inclus dans chaque location, car
  nginx n'herite pas des `add_header` d'un niveau superieur des qu'une location en definit un).
- `conf/api-common.conf` : nettoyage des en-tetes d'identite, cache de l'API, timeouts communs.
- `conf/staff-proxy.conf`, `conf/atm-proxy.conf` : reglages des routes personnel / DAB.
- `conf/atm-access.conf` : restriction facultative d'acces a `/api/atm/` (par defaut `allow all`).
- `conf/json-errors.conf`, `conf/api-error-headers.conf` : erreurs JSON generees par nginx.
- `https-redirect.conf` + `docker-entrypoint.d/40-https-redirect.sh` : redirection HTTP -> HTTPS.
- `Dockerfile` + `Dockerfile.dockerignore` : image multi-etapes (build des deux Vite, puis nginx).
- `gen-certs.sh` : certificats de test (reutilise `scripts/generate_test_certs.sh`).
- `test_routing.sh` : verification reelle du routage (voir plus bas).

## Routage de l'API : liste blanche

Les routes du personnel sont enumerees explicitement ; tout le reste de `/api/` est refuse par
nginx. Choix de la liste blanche : une route ajoutee plus tard au backend (ou la documentation
OpenAPI de FastAPI, active par defaut) n'est jamais exposee par accident.

- Relayees (prefixe `/api` retire) : `POST /auth/login` (limite de debit), `POST /auth/logout`,
  `GET /auth/me`, `POST /auth/approval`, `POST /enroll` (22 Mio), `GET /clients`,
  `GET /clients/{id}`, `GET /clients/{id}/transactions`, `POST /accounts/{id}/suspend|reactivate`,
  `PUT|DELETE /templates/{id}` (22 Mio), `POST /withdrawals/alternative`,
  `GET /audit/events`, `GET /audit/integrity`, `GET /metrics`, `GET /metrics/real`. Les identifiants sont limites a
  `[A-Za-z0-9_-]+` ; la methode est controlee par le backend (405 sinon). Les ancres utilisent `\z`
  (et non `$`, qui accepterait un saut de ligne final).
- Refusees explicitement (403 JSON `forbidden`) : `/api/auth/challenge`, `/api/verify`,
  `/api/auth/totp/verify`, `/api/withdrawals/authorize` : le signer est le seul chemin public des
  quatre routes DAB. Les variantes `//`, `/./` et `%2F` sont normalisees ou decodees par nginx
  avant la comparaison, donc refusees aussi.
- Tout autre chemin (`/api/docs`, `/api/redoc`, `/api/openapi.json`, `/api/unknown`...) : 404 JSON
  `not_found`. `/api/atm/<autre>` : 404 ; methode autre que `POST` sur les quatre routes : 405
  avec `Allow: POST` ; chaine de requete (`?x=1`) : transmise et couverte par la signature.

Le signer recoit exactement `/auth/challenge`, `/verify`, `/auth/totp/verify`,
`/withdrawals/authorize` (chemin fixe dans `proxy_pass`) : il signe la cible que FastAPI verra,
chemin **et** chaine de requete (E3-5). nginx transmet la query telle quelle (aucun `$args`
reconstruit) ; le signer la signe et la relaie. Une query ajoutee ou modifiee apres signature
fait echouer le HMAC cote backend (401).

## Flux et protections

```
navigateur --TLS 1.2/1.3--> nginx --HTTPS verifie, reseau interne--> backend   (personnel, JWT)
navigateur --TLS 1.2/1.3--> nginx --HTTPS verifie--> signer --HTTPS verifie--> backend (DAB, HMAC)
backend --TLS verify-full--> PostgreSQL
```

1. Navigateur -> nginx : TLS (TLS 1.2 et 1.3, suites AEAD a echange ECDHE, tickets de session
   desactives). Certificat de test signe par une AC locale (voir `gen-certs.sh`).
2. nginx -> backend, nginx -> signer, signer -> backend : **HTTPS verifie** (R-101 / S-052).
   `conf/upstream-tls.conf` : `proxy_ssl_verify on`, `proxy_ssl_trusted_certificate
   /etc/nginx/internal-ca.crt` (AC interne de test, montee en lecture seule), `proxy_ssl_name`
   = `backend` / `atm-signer` (SAN des certificats), TLS 1.2/1.3. Sans ce fichier nginx ne demarre
   pas. Certificats : `deploy/gen-internal-certs.sh` (AC distincte de celle du navigateur ; cle de
   l'AC detruite apres emission ; `gen-certs.sh` l'appelle). Aucun mode « sans verification »
   n'existe. **mTLS interne** : nginx presente `/etc/nginx/internal-client/client.{crt,key}`
   (`proxy_ssl_certificate`) au backend et au signer, qui l'exigent ; le signer et le backend
   presentent le leur pour joindre le backend puis PostgreSQL (`sslcert`/`sslkey`,
   `clientcert=verify-ca`). Le backend -> PostgreSQL est donc en TLS verifie et mutuel (voir le
   README racine). Seul le port 80 de nginx (redirection) reste en HTTP.
   Preuve par le comportement (`deploy/compose-smoke.sh`, section 9) : un client TLS du conteneur
   nginx (busybox wget, `SSL_CERT_FILE` = la meme AC) joint backend et signer en HTTPS, est refuse
   en clair, refuse sans l'AC et refuse par IP (hors SAN) ; trois nginx jetables, avec le MEME
   `conf/upstream-tls.conf` que la production devant le vrai backend, repondent 200 avec la bonne AC
   et le bon nom, et 502 avec une AC inconnue ou un mauvais `proxy_ssl_name`.
3. Authentification HMAC du DAB : le signer ajoute `X-ATM-ID/Timestamp/Nonce/Signature` (et
   `X-Transaction-Signature` pour le retrait). C'est une authentification applicative, **pas** du
   chiffrement : le HMAC ne protege pas la confidentialite du corps.
4. mTLS : **externe** sur le listener 8443 des DAB (hote `127.0.0.1:8444`, voir la section dediee
   ci-dessous) et **interne** entre nginx, le signer, le backend et PostgreSQL, avec des AC de test
   distinctes. Le listener public 443 n'exige aucun certificat client. Le mTLS s'ajoute au HMAC, il
   ne le remplace pas.

En-tetes (sur `/api/` et `/api/atm/`) : `X-ATM-ID`, `X-ATM-Timestamp`, `X-ATM-Nonce`,
`X-ATM-Signature`, `X-Transaction-Signature`, `Forwarded`, `X-Forwarded-Host`,
`X-Forwarded-Port`, `Proxy` sont supprimes (une valeur vide dans `proxy_set_header` fait
supprimer l'en-tete, verifie avec un amont factice) ; `X-Forwarded-For` et `X-Real-IP` sont
**remplaces** par `$remote_addr` (jamais `$proxy_add_x_forwarded_for`) ; `X-Forwarded-Proto` vaut
`$scheme` ; `Host` est fixe. `Authorization` et `X-Supervisor-Approval` passent.

Adresse IP du client : lancer le backend avec `--workers 1 --proxy-headers
--forwarded-allow-ips=<IP fixe de nginx>` (jamais `*`). uvicorn ne fait confiance a
`X-Forwarded-For` que si la connexion vient de cette IP ; comme nginx ecrase l'en-tete par
l'adresse TCP du client, une valeur forgee par le navigateur n'atteint jamais le limiteur par IP.
Limites a connaitre : derriere Docker, l'adresse vue par nginx peut etre celle de la passerelle du
reseau Docker (proxy userland) et non celle du poste ; et le signer ne transmet pas l'IP du client :
pour les routes DAB le backend voit l'adresse du signer (les limiteurs par IP de ces routes sont
donc communs).

Reponses : les erreurs du backend et du signer (4xx/5xx, corps JSON `{"detail":{"code",...}}`,
`Retry-After`, `WWW-Authenticate`) sont relayees telles quelles (`proxy_intercept_errors off`).
Seules les erreurs generees par nginx ont un corps JSON : 400 `bad_request`, 403 `forbidden`,
413 `payload_too_large`, 429 `rate_limited` (avec `Retry-After`), 502/503/504
`upstream_unavailable`. `Cache-Control: no-store` et `Pragma: no-cache` sur toutes les reponses
`/api/` (ceux du service sont masques : un seul en-tete).

Statique : `/<app>/assets/*` (fichiers hashes) `public, max-age=31536000, immutable` ; `index.html`
et autres fichiers `no-cache` ; un fichier avec extension absent donne 404, jamais `index.html`.
Rechargement d'une route React (`/agency/clients`, `/atm/resultat`) : `index.html`.

## Limites, delais, journaux

- Corps : 22 Mio (= limite du signer) sur `/api/atm/verify`, `/api/enroll`, `/api/identify`, `PUT /api/templates/*` ;
  1 Mio ailleurs. Au-dessus : 413 JSON.
- Erreurs 431/400 de nginx sur des en-tetes trop gros : reponse nginx sans corps JSON garanti (documente, non corrige). Les URI ou Host invalides donnent un 400 JSON (`/_e400`, URI interne).
- Delais : en-tetes 10 s, corps 30 s (entre deux lectures), envoi 30 s, connexion amont 5 s,
  lecture amont 35 s pour le DAB (au-dessus des 30 s du DAB et des 10 s signer -> backend) et 60 s
  pour le personnel. Non testes (trop longs). Amont arrete : 504 JSON genere par nginx, verifie par `test_routing.sh`. Amont fige (`kill -STOP`) : 504 apres 60 s observe manuellement une fois, hors script. `Retry-After` du 429 de nginx : 2 s (coherent avec 30 requetes/minute).
- `proxy_request_buffering on` : nginx recoit tout le corps (protege le signer des clients lents,
  applique la taille), puis le transmet octet pour octet avec le meme `Content-Type` et la meme
  frontiere multipart. Pas de nouvelle tentative (`proxy_next_upstream off`) : rejouer un POST signe
  consommerait un nonce. `keepalive_timeout 4s` cote amont evite un 502 sur connexion reutilisee.
- Debit : `limit_req` 30 requetes/minute (rafale 10) sur `/api/auth/login`, 10/s (rafale 30) sur
  `/api/atm/*`, 100 connexions par IP. Les limiteurs applicatifs (5 echecs par compte, 20 par IP,
  3 essais par defi, 429 `fallback_required`) restent la reference.
- Journal d'acces (stdout) : `$remote_addr`, date, methode et chemin public `/api/...` (variable `$log_path`, extraite de `$request_uri`, donc le chemin recu et non le chemin reecrit ; **sans** query),
  statut, taille, duree, user-agent. Ni `$request`, ni `$args`, ni `Authorization`, ni `X-*`, ni corps.
- Journal d'erreurs (stderr, niveau `warn`, conserve) : **attention**, une ligne d'erreur nginx cite la
  requete avec sa query string (constate : un 504 sur `GET /api/clients?q=...` ecrit `request:
  "GET /api/clients?q=..."` et l'URL amont). Aucun jeton ni corps. Recommandation : jamais de
  donnee sensible (CNIE, jeton, code) dans une query string ; traiter le journal d'erreurs comme
  sensible ; option plus discrete : `error_log /dev/stderr crit;` (moins de lignes, la query reste
  citee dans celles qui subsistent).
- `server_tokens off` : pas de numero de version.

## TLS et HSTS

`gen-certs.sh` appelle `scripts/generate_test_certs.sh` vers `deploy/nginx/certs/`
(ignore par git), puis renomme le certificat `backend` (SAN `localhost`, `127.0.0.1`, `serverAuth`)
en `server.crt/server.key`, supprime le certificat client DAB et la cle de l'AC. Le client doit
faire approuver `certs/ca.crt` (`curl --cacert`). Les certificats ne sont jamais copies dans
l'image : montes en lecture seule dans `/etc/nginx/certs`. Ce sont des certificats de test.

HSTS n'est **pas** active : il s'applique par nom d'hote (pas par port), donc sur `localhost` il
forcerait HTTPS sur tous les autres serveurs locaux, et avec une AC de test il supprimerait le
contournement de l'avertissement du navigateur. Hors local, avec un vrai certificat, ajouter dans
`conf/security-headers.conf` : `add_header Strict-Transport-Security "max-age=31536000" always;`.

CSP : `default-src 'self'; script-src 'self'; style-src 'self'; img-src 'self' data: blob:;
font-src 'self'; connect-src 'self'; object-src 'none'; base-uri 'self'; form-action 'self';
frame-ancestors 'none'`. `data:` pour le QR TOTP, `blob:` pour les apercus de captures. Les deux
builds ne contiennent ni script ni style inline (voir verification). Autres en-tetes :
`X-Content-Type-Options: nosniff`, `Referrer-Policy: no-referrer`, `Permissions-Policy` (camera,
micro, geolocalisation desactives), `X-Frame-Options: DENY`, COOP/CORP `same-origin`.

## Listener mTLS pour les DAB (8443, R-023 / R-134)

Un second bloc `server` ecoute sur `8443` (dans le conteneur) avec `ssl_verify_client on` : le
certificat client est obligatoire et doit etre signe par `certs/client-ca.crt` (AC client de test).
Il ne relaie **que** les quatre routes DAB (`/api/atm/auth/challenge`, `/verify`,
`/auth/totp/verify`, `/withdrawals/authorize`, memes regles que sur 443 : POST seul, query signee,
meme signer) ; tout autre chemin recoit 404 JSON. Le listener 443 est inchange (pas de certificat
client, `/api/atm/*` reste accessible comme avant). Sans certificat, ou avec un certificat d'une
autre AC, nginx repond 400 (ou la poignee de main echoue, selon le client et la version TLS) avant
tout routage : rien n'atteint le signer.

- Compose : `127.0.0.1:${MTLS_PORT:-8444}:8443`, toujours lie a la boucle locale (pas `BIND_ADDR`).
  Le port hote par defaut est 8444 et non 8443, car 8443 est deja le port public HTTPS du Compose.
- Certificats : `gen-mtls-certs.sh` (appele par `gen-certs.sh`) cree, sans jamais ecraser
  l'existant : `certs/client-ca.crt` (seul fichier monte dans nginx), puis dans `certs-client/` :
  `client.crt/.key` (valide), `wrong-ca.crt` et `wrong-client.crt/.key` (signe par une AUTRE AC, pour
  les essais negatifs). Cles en mode 600, ignorees par git (`*.key`, `*.crt`, `certs-client/`).
  `FORCE=1` regenere uniquement ces six fichiers. Le certificat serveur est celui de `gen-certs.sh`.
- Essai : `curl --cacert deploy/nginx/certs/ca.crt --cert deploy/nginx/certs-client/client.crt
  --key deploy/nginx/certs-client/client.key -X POST -H 'Content-Type: application/json' -d '{...}'
  https://localhost:8444/api/atm/auth/challenge`.
- **Limite honnete** : ce sont des certificats de TEST, generes localement. Le signer reste le
  detenteur du secret HMAC ; l'AC de test n'est ni protegee, ni revocable (pas de CRL/OCSP), pas de
  duree de vie courte ni de renouvellement. De vrais DAB exigeraient une PKI de production (AC
  protegee, un certificat par DAB dans un module materiel, revocation, rotation). Le certificat
  client prouve la possession d'une cle, pas l'integrite du poste DAB. Les liens internes
  (nginx -> signer -> backend) sont en TLS verifie avec une AC interne distincte, elle aussi de test.

## Redirection HTTP -> HTTPS avec un port public non standard

Ports internes 80/443. `PUBLIC_HTTPS_PORT` (defaut 443) donne le port HTTPS vu par le navigateur
(ex. `8443` si l'hote publie `8443:443`) ; `PUBLIC_HOST` (facultatif) impose le nom d'hote, sinon
l'en-tete `Host` sans port est repris. Le script d'entree ecrit `return 301
https://<hote>:<port>$request_uri;`. **Risque residuel** : sans `PUBLIC_HOST`, la redirection reflete l'en-tete `Host` recu
(verifie : `Host: evil.example` donne `Location: https://evil.example:<port>/...`). Elle ne sert que
la requete de l'appelant, mais `PUBLIC_HOST` doit etre defini en deploiement (le Lot 4 le fixera) ;
avec `PUBLIC_HOST` defini, le `Host` forge est ignore (verifie). Les redirections de nginx (`/agency` -> `/agency/`) sont
relatives (`absolute_redirect off`), donc correctes avec n'importe quel port.

## Commandes

```bash
# 1. certificats de test (ignores par git)
deploy/nginx/gen-certs.sh
# 2. image (contexte = racine du depot ; filtre : deploy/nginx/Dockerfile.dockerignore)
docker build -f deploy/nginx/Dockerfile -t lot3-nginx .
# 3. verification de la configuration
docker run --rm -v "$PWD/deploy/nginx/certs:/etc/nginx/certs:ro" \
  -v "$PWD/deploy/internal-certs/ca.crt:/etc/nginx/internal-ca.crt:ro" \
  -v "$PWD/deploy/internal-certs/nginx:/etc/nginx/internal-client:ro" \
  --add-host backend:127.0.0.1 --add-host atm-signer:127.0.0.1 lot3-nginx nginx -t
# 4. execution : en pratique via Docker Compose (backend et signer en HTTPS, certificats internes).
#    Hors Compose, backend et signer doivent repondre en HTTPS (SAN backend / atm-signer) sous ces noms.
curl --cacert deploy/nginx/certs/ca.crt https://localhost:8443/agency/
```

nginx refuse de demarrer si `backend` ou `atm-signer` ne se resolvent pas (echec rapide voulu) : en
Docker Compose (Lot 4), `depends_on` les services internes.

## Verification (`test_routing.sh`)

Prerequis : image construite, certificats generes, backend et signer en marche (base jetable
seedee, `DEMO_INITIAL_BALANCE=5000.00`), variables `STAFF_PASSWORD`, `FACE_ENR`, `FP_ENR`,
`FACE_VER`, `FP_VER` (PNG synthetiques de `biometrics.evaluation.experiments.generate_capture`),
facultativement `BAD_FACE`/`BAD_FP` (autre identite). Le script demarre et supprime ses propres
conteneurs `lot3-nginx`, `lot3-echo`, `lot3-tlsfront`, `lot3-nginx-echo`, `lot3-nginx-host` et les reseaux
`lot3-net` et `lot3-net-real` (un second nginx devant un amont factice HTTPS qui renvoie les en-tetes
recus). Le backend et le signer reels tournent en HTTP sur l'hote (8000/8080) : `lot3-tlsfront` est un
relais TLS jetable (certificats de `deploy/internal-certs`, SAN `backend` / `atm-signer`) qui les
precede, de sorte que nginx les joint en HTTPS verifie comme en Compose. Il faut donc
`deploy/gen-internal-certs.sh` (variable `INTERNAL_CERTS`). Ports hote : 8081, 8443, 9444 (mTLS), 9080, 9443. Les cas mTLS (section 6d) utilisent `certs-client/`
(`MTLS_DIR` pour changer).
Il affiche `[ok]`, `[FAIL]` ou `[skip]` et un bilan ; code de retour 0 si aucun echec.

## Risques residuels

- Quiconque atteint `/api/atm/` obtient des requetes signees : le signer signe ce que le navigateur
  envoie et n'est pas une preuve d'identite materielle du DAB. Le backend reste l'autorite (defi,
  biometrie, TOTP, signature de transaction). `conf/atm-access.conf` permet de limiter par IP.
- E3-5 corrige : `X-ATM-Signature` couvre la cible (chemin et query) et le SHA-256 du corps brut.
- Verification actuelle : `test_routing.sh` 292 reussis ; `deploy/compose-smoke.sh` 102 reussis.
- Liens internes en HTTPS verifie et mutuel (mTLS, AC interne de test : nginx, backend, atm-signer,
  PostgreSQL) ; mTLS externe sur le listener 8443 des DAB, avec une AC de test distincte (voir la
  section dediee) ; le listener 443 n'exige aucun certificat client.
- Journal d'erreurs : peut contenir des query strings (voir plus haut).
- Certificat de test, pas de HSTS, pas de limitation fine par utilisateur (limiteurs par IP, qui
  peuvent regrouper des postes derriere un meme NAT ou la passerelle Docker).
- Le conteneur nginx s'execute avec un processus maitre root (image officielle) ; les processus de
  travail tournent sous l'utilisateur `nginx`.
- Navigateur : les pages `/agency/`, `/agency/clients`, `/atm/`, `/atm/resultat` ont ete chargees
  dans Chrome headless (`--dump-dom`, console journalisee) : aucune violation CSP n'a ete rapportee
  (un temoin positif avec script inline en rapporte bien une). Le projet Playwright `e2e/` (R-161,
  8 tests, Chromium headless, pile Compose reelle, captures `docs/captures/e2e_*.png`) execute en plus
  des parcours interactifs ; il n'est pas lance par la CI, et le retrait avec TOTP n'y est pas couvert.
- Sonde de sante Compose : `wget --no-check-certificate` sur `https://127.0.0.1/healthz`, boucle
  locale du conteneur (limite assumee : busybox ne verifie pas une AC).
- Derriere Docker, l'adresse cliente vue par nginx puis par le backend est celle de la passerelle du
  reseau `edge` ; pour les routes DAB, le backend voit l'adresse du signer.

## Pour Docker Compose (Lot 4, documentation seulement, rien de ceci n'est configure ni teste ici)

- **Resolution des noms** : nginx resout `backend` et `atm-signer` une seule fois au demarrage.
  Utiliser `depends_on` (`condition: service_healthy` ou `service_started`), `restart:
  unless-stopped`, ou des IP fixes ; apres la recreation d'un service, `nginx -s reload` (sinon
  nginx garde l'ancienne IP).
- **Sante** : l'image n'a ni `USER` ni `HEALTHCHECK`. `/healthz` n'existe qu'en HTTPS : healthcheck
  Compose en HTTPS (`wget --no-check-certificate -qO- https://localhost/healthz` ou `--ca-certificate`).
- **Systeme de fichiers en lecture seule** : le script d'entree ecrit `/etc/nginx/https-redirect.conf` ;
  `read_only: true` exige un `tmpfs` ou un volume pour ce fichier, ainsi que pour `/var/cache/nginx`
  (corps de requete tamponnes) et `/run`.
- **Backend** : `--workers 1 --proxy-headers --forwarded-allow-ips=<IP fixe de nginx sur le reseau
  interne>` (jamais `*`) ; definir `PUBLIC_HTTPS_PORT` et `PUBLIC_HOST`.
- **Tests E2E repetes** : le limiteur nginx du login (30 requetes/minute, rafale 10, `nginx.conf`,
  `limit_req_zone ... zone=login`) peut gener des essais enchaines depuis une meme IP ; en test,
  monter un `nginx.conf` ajuste (rate plus haut) plutot que d'affaiblir la configuration livree.
  Le limiteur applicatif du backend reste actif.
