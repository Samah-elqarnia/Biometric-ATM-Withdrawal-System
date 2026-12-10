# `security/` — sécurité et confiance numérique (étudiant 3)

Package autonome (aucune dépendance à FastAPI) utilisé par
`backend/app/security_boundary.py`. Il ne lit aucun secret depuis le dépôt :
toutes les clés viennent de l'environnement et une valeur absente ou malformée
lève `SecurityConfigurationError` (HTTP 503, jamais un repli non protégé). La
réponse dit seulement `{"code":"security_misconfigured","message":"Security service is
not configured"}` ; le nom de la variable manquante n'apparaît que dans les journaux
du serveur (E3-7). L'application démarre sans clés (tests, développement) : le
refus a lieu à la première opération qui en a besoin.

## Contenu

| Module | Rôle |
|---|---|
| `config.py` | Lecture stricte des secrets (JWT, HMAC, clés AES, secrets DAB, TOTP, quotas). |
| `errors.py` | Erreurs typées avec code HTTP (`401/403/409/422/429/503`). |
| `encryption/aes_encryption.py` | AES-256-GCM, nonce aléatoire de 96 bits par chiffrement, AAD, enveloppe `BTM1`. |
| `encryption/key_management.py` | Clés versionnées `{"v1": base64}`, rotation sans réécriture, refus d'une version inconnue. |
| `authentication/password_hashing.py` | Argon2id (19 MiB, 2 passes) ; vérification bcrypt des lignes héritées. |
| `authentication/jwt_handler.py` | HS256 uniquement, `exp/iat/iss/aud/sub/jti/typ` obligatoires, pas d'`alg: none`. |
| `authentication/atm_auth.py` | Signature HMAC-SHA256 du texte `atm_id\ntimestamp\nnonce\nMÉTHODE\nchemin` (champs séparés par des sauts de ligne, voir « Textes canoniques » ci-dessous), dérive d'horloge, nonce à usage unique. DAB inconnu et signature fausse : même erreur « Invalid ATM authentication », même calcul HMAC (E3-13). |
| `authentication/authentication.py` | Vérification des identifiants, jetons d'accès et d'approbation liés à une opération. |
| `authorization/` | Rôles `agent`/`supervisor`/`auditor`/`admin` et matrice de permissions explicite, seule source des gardes des routes (`backend.app.security_boundary.require`). |
| `anti_replay/challenge.py` | Nonce de défi, empreinte de liaison (client, compte, DAB, montant, expiration). |
| `anti_replay/nonce_manager.py` | Mémoire de nonces à TTL (usage unique). |
| `transaction_security/transaction_integrity.py` | Empreinte déterministe + signature de la transaction exacte (montant, compte, session, clé d'idempotence) et de l'approbation superviseur. |
| `totp/totp_service.py` | RFC 6238 sans dépendance externe, anti-rejeu par pas de temps, URI `otpauth://` (libellé = `client_id`, jamais la CNIE, E3-8). |
| `audit/audit_logger.py` | HMAC chaîné : chaque événement couvre le HMAC du précédent. |
| `audit/audit_integrity.py` | Vérification de la chaîne (altération, suppression, réordonnancement). |
| `rate_limiting/limiter.py` | Fenêtre fixe par clé (connexions, codes TOTP). |

## Rôles (E3-2)

| Rôle | Permissions (`security/authorization/roles.py`) | Routes |
|---|---|---|
| `agent` | `enroll_client`, `view_clients`, `execute_alternative` | `/enroll`, `/clients*`, `/withdrawals/alternative` (exécution, avec l'approbation d'un superviseur) |
| `supervisor` | `enroll_client`, `view_clients`, `manage_templates`, `suspend_account`, `issue_approval`, `identify_subject` | `/enroll`, `/clients*`, `/accounts/{id}/suspend` et `/reactivate`, `PUT`/`DELETE /templates/{id}`, `/auth/approval`, `POST /identify` (désactivée par défaut, `ENABLE_IDENTIFICATION`) |
| `auditor` | `view_audit` | `/audit/events`, `/audit/integrity` **uniquement** |
| `admin` | `view_metrics`, `view_config` | `/metrics`, `/admin/status` **uniquement** (aucun accès aux clients, aux gabarits ni au journal) |
| tout rôle du personnel | — (jeton valide seulement) | `GET /auth/me`, `POST /auth/logout` (E3-6 : la session de l'appelant ; seules exceptions, explicites, au test de dérive) |

Un test (`backend/app/tests/test_rbac_http.py`) vérifie que chaque route du
personnel demande exactement la permission prévue : la matrice ne peut plus
dériver des gardes réels. Les deux seules exceptions, listées explicitement dans le
test, sont `/auth/me` et `/auth/logout` : elles ne portent que sur la session de
l'appelant et demandent un jeton valide, sans permission.

Révocation (E3-6) : le `jti` d'un jeton présenté à `/auth/logout` est enregistré dans
`revoked_tokens` jusqu'à l'expiration du jeton ; `get_actor` refuse alors ce jeton (401).
Le jeton d'approbation superviseur est **à usage unique** : son `jti` est inscrit dans
`used_approvals` (migration `0006`) au moment de l'exécution ; une seconde présentation
répond `403 approval_reused`. Un nouvel essai (après une erreur réseau) demande donc une
nouvelle approbation ; la clé d'idempotence continue d'empêcher tout double débit.

## Textes canoniques signés par le DAB (E3-11)

Les deux signatures sont des HMAC-SHA256 en **hexadécimal minuscule**, calculés avec
le secret du DAB (`ATM_KEYS[atm_id]`). Les champs sont séparés par un **saut de ligne**
`\n` (jamais par `|`) ; aucun champ ne peut contenir de saut de ligne.

**1. Requête DAB** (`X-ATM-Signature`, `security/authentication/atm_auth.py`) : le HMAC
porte directement sur le texte

```text
<atm_id>\n<timestamp>\n<nonce>\n<MÉTHODE en majuscules>\n<chemin[?chaîne de requête]>\n<SHA-256 hexadécimal du corps brut>
```

Le dernier champ est le SHA-256 (hexadécimal minuscule) des octets exacts du corps de la
requête ; un corps vide donne `e3b0c44298fc1c149afbf4c8996fb92427ae41e4649b934ca495991b7852b855`
(E3-5). Une signature calculée sans empreinte du corps (ancien format à cinq champs) est
refusée, sans compatibilité ascendante. La cinquième ligne est la **cible exacte** de la
requête : le chemin seul, ou `chemin?chaîne` si une chaîne de requête est présente (le `?`
n'apparaît que dans ce cas, donc une requête sans query garde la signature historique). La
chaîne de requête est donc signée : nginx et le signer la transmettent telle quelle, et
l'ajouter ou la modifier après signature donne `401 authentication_failed`. Le corps modifié
après signature, ou une signature rejouée, donnent `401 authentication_failed` /
`409 replay_detected`.

**2. Transaction** (`X-Transaction-Signature`, `security/transaction_security/transaction_integrity.py`) :
on construit le texte `withdrawal` suivi des champs **triés par nom**, au format
`nom=valeur` ; on calcule son **SHA-256 en hexadécimal** (l'empreinte) ; on signe
**cette chaîne hexadécimale** avec HMAC-SHA256. Le montant est **toujours écrit avec
2 décimales** : le serveur reconstruit `amount=300.00` même si le corps JSON envoie
`300`. Un DAB qui signe `amount=300` reçoit donc `422 integrity_failure`, et
`amount=300.00` donne 200.

Exemple vérifiable (recalculé par `security/tests/test_documented_examples.py`) avec le
secret `demo-atm-secret-0123456789abcdef0123456789abcdef` :

| Champ | Valeur |
|---|---|
| `atm_id` | `55555555-5555-4555-8555-555555555555` |
| `client_id` | `11111111-1111-4111-8111-111111111111` |
| `account_id` | `22222222-2222-4222-8222-222222222222` |
| `session_id` (= `verification_id`) | `33333333-3333-4333-8333-333333333333` |
| `challenge_id` | `44444444-4444-4444-8444-444444444444` |
| `idempotency_key` | `demo-key-0001` |
| `amount` | `300` dans le corps JSON, `300.00` dans le texte signé |

```text
withdrawal
account_id=22222222-2222-4222-8222-222222222222
amount=300.00
atm_id=55555555-5555-4555-8555-555555555555
challenge_id=44444444-4444-4444-8444-444444444444
client_id=11111111-1111-4111-8111-111111111111
idempotency_key=demo-key-0001
session_id=33333333-3333-4333-8333-333333333333
```

- SHA-256 hexadécimal de ce texte (sans saut de ligne final) :
  `7a57f7ee05ad061fc7446e2e6c4f1f8f0c28f2e2d8bd9fdc1df93fd85be0e75e`
- `X-Transaction-Signature` = HMAC-SHA256(secret, empreinte hexadécimale) :
  `681d1534db5f51671c011f15098a53b3a7047b95a8b36c3fd9ec7463fc19fecc`

Pour la requête `POST /withdrawals/authorize` du même DAB, avec
`X-ATM-Timestamp: 1700000000`, `X-ATM-Nonce: 0123456789abcdef0123456789abcdef` et le corps
JSON compact (sans espace, dans cet ordre de champs)
`{"client_id":"11111111-1111-4111-8111-111111111111","account_id":"22222222-2222-4222-8222-222222222222","session_id":"33333333-3333-4333-8333-333333333333","challenge_id":"44444444-4444-4444-8444-444444444444","idempotency_key":"demo-key-0001","amount":"300.00"}`
dont le SHA-256 est `9a9234219cc0c8e508e5e79e7168e00ee4f1c6eb9cf90906cd965024107cd435`, le
texte signé est
`55555555-5555-4555-8555-555555555555\n1700000000\n0123456789abcdef0123456789abcdef\nPOST\n/withdrawals/authorize\n9a9234219cc0c8e508e5e79e7168e00ee4f1c6eb9cf90906cd965024107cd435`
et `X-ATM-Signature` vaut
`3cd40d23b2935c069e353742a62d74073f64ac0f7b22bebf6ee896f7376ff428`.

Ce vecteur est vérifié à l'identique par `security/tests/test_documented_examples.py` (Python)
et `deploy/atm-signer/signer.test.js` (Node).

## Variables d'environnement

Voir `.env.example` à la racine. Génération :

```bash
python -c "import secrets; print(secrets.token_urlsafe(48))"   # JWT_SECRET, AUDIT_HMAC_KEY (et SECURITY_HMAC_KEY, réservée)
python -m security.encryption.key_management                    # clé AES-256 base64
```

`ATM_KEYS` est un objet JSON `{"<atm_id>": "<secret de 32+ caractères>"}`.

`SECURITY_HMAC_KEY` est **réservée, non utilisée actuellement** (E3-10) :
`security.config.security_hmac_key()` existe, mais aucun code de production ne
l'appelle (les signatures de transaction utilisent le secret du DAB, le journal
utilise `AUDIT_HMAC_KEY`). Elle n'est pas exigée au démarrage ; les `conftest.py` la
définissent seulement pour garder la fonction testable.
Aucune clé DAB, aucun secret TOTP et aucune clé AES ne doit être livré au
navigateur ni commité.

## Tests

```bash
python -m pytest -q security/tests
```

Chiffres actuels : `security/tests` 75 réussis ; avec `backend/app/tests` (213 réussis, 2
ignorés sans PostgreSQL) et `biometrics/tests` (82), l'ensemble donne 370 réussis, 2 ignorés. Le
signer (`deploy/atm-signer`, `npm test`) compte 13 tests.

Correspondance avec les fichiers demandés par la répartition du travail :

| Demandé | Livré |
|---|---|
| `test_authentication.py` | `test_jwt.py`, `test_password_hashing.py`, `test_atm_auth.py` (non renommés : trois fichiers couvrent trois sujets distincts, JWT, mots de passe et signature des DAB, et aucun ne représente à lui seul « l'authentification ») |
| `test_encryption.py` | `test_encryption.py` |
| `test_anti_replay.py` | `test_anti_replay.py` |
| `test_transaction_security.py` | `test_transaction_security.py` (renommé depuis `test_transaction_integrity.py`) |
| `test_rbac.py` | `test_rbac.py` |
| `test_audit.py` | `test_audit.py` (renommé depuis `test_audit_chain.py`) |
| — | `test_totp.py`, `test_rate_limiting.py` (non demandés) |

Les tests fixent eux-mêmes des clés jetables (voir `security/tests/conftest.py`) ;
le chiffrement réel est exercé, aucun mode « test-only » n'existe plus.

## Identification 1:N (S-039 / R-081) : risque et drapeau

`POST /identify` cherche, parmi tous les gabarits actifs, à qui appartiennent un
visage et une empreinte. C'est l'opération la plus intrusive du système : une
vérification 1:1 confirme une identité déclarée, l'identification 1:N en **découvre**
une, ce qui permet de reconnaître une personne à son insu (surveillance, pistage) et
multiplie les faux positifs avec la taille de la base. Elle n'est donc **désactivée par
défaut** (`ENABLE_IDENTIFICATION=0`) et ne doit être activée qu'après une analyse
d'impact (finalité, base légale, minimisation) :

- désactivée, la route répond 404 `not_found` à tout le monde (même corps que nginx
  pour un chemin inconnu), avant l'authentification : son existence n'est pas révélée
  (convention du dépôt pour une route absente) ;
- activée, réservée au rôle `supervisor` (permission `identify_subject`), jamais
  relayée côté DAB (nginx : `/api/atm/identify` renvoie 404), limitée à 5 requêtes par
  minute et par utilisateur (429 + `Retry-After`, compteur en base) ;
- mêmes seuils et même fusion que la vérification (aucun seuil spécifique) ; tous les
  candidats sont toujours évalués (pas de sortie anticipée) et le seul résultat est le
  meilleur candidat accepté, sous forme de pseudonyme et de score fusionné, sinon 404
  `no_match` identique quel que soit le nombre de candidats ; jamais de liste classée ;
- les clients `revoked` et `deleted` ne sont jamais appariés ; les clients `suspended` le sont
  (le personnel peut ainsi retrouver un sujet connu, la suspension ne concernant que les retraits) ;
- journal `identify_attempt` (acteur seul) et `identify_match` (acteur + pseudonyme dans
  `detail`) : ni nom, ni CNIE, ni donnée biométrique. Le pseudonyme n'est volontairement
  pas écrit dans `subject_id` du journal, qui ne contient que des `client_id` ;
- le score exposé est réservé au superviseur ; il ne doit pas être affiché au client.

## Limites assumées

- Nonces DAB et compteurs de limitation : les classes du paquet `security`
  (`NonceManager`, `RateLimiter`) restent **en mémoire du processus** (défaut des
  tests unitaires et de l'usage autonome). Le backend les remplace au démarrage par
  `DbNonceStore` et `DbRateLimiter` (`backend/app/services/persistent_state.py`),
  de même interface, adossés aux tables `used_nonces` et `rate_limit_counters`
  (migration `0005`). Un nonce consommé, un verrouillage de connexion ou la limite
  TOTP survivent donc à un redémarrage, et sont partagés entre réplicas qui
  utilisent la même base : un rejeu ne peut plus passer d'un réplica à l'autre.
  Les nonces et les clés de compteurs (identifiant, IP, session) ne sont stockés
  que sous forme d'empreinte HMAC-SHA256 (clé `SECURITY_HMAC_KEY`). Les entrées
  expirées sont purgées périodiquement par le chemin d'écriture (et par
  `purge_expired`). Si la base est indisponible, un nonce est **refusé** (échec
  fermé) et la limitation renvoie une erreur 500 plutôt que de laisser passer.
  `STATE_STORE=memory` force le mode mémoire (tests, processus unique jetable).
  Les compteurs d'échecs biométriques par client sont déjà en base (`0003`).
  Limite restante : le comptage est atomique par ligne (UPDATE), mais la
  fenêtre est fixe et l'horloge murale de chaque réplica doit rester synchronisée.
- La révocation des JWT combine le statut du compte (`users.status`) et une
  liste de révocation par `jti` : `POST /auth/logout` inscrit le `jti` du jeton
  dans la table `revoked_tokens` (migration `0004`), consultée à chaque requête
  authentifiée du personnel.
- TOTP (R-105) : 5 essais par minute et par session (429 `rate_limited`). Après 3 codes faux
  consécutifs sur une session, la session est bloquée (statut `blocked`) : 429 `fallback_required`
  avec `Retry-After`, le client est orienté vers l'agence pour la même durée que trois refus
  biométriques (`CLIENT_FAILED_WINDOW_SECONDS`), et `totp_session_locked` est journalisé. Les compteurs
  d'échecs sont les événements `totp_failed` de la session (persistants).
- Connexion du personnel (R-105) : `LOGIN_MAX_ATTEMPTS` vaut **5** échecs par compte sur
  `LOGIN_WINDOW_SECONDS` (300 s), avec une limite par adresse IP de 4 fois cette valeur ; au-delà, 429
  `rate_limited` avec `Retry-After` et événement `staff_login_blocked`. Le DAB, lui, bloque à **3**
  refus par client (`MAX_ATTEMPTS`, 900 s). Les deux seuils ne sont pas alignés : choix de conception,
  non exigé par le sujet. Justification : au DAB, chaque échec est une tentative biométrique possible d'un
  imposteur et un blocage du client oriente vers l'agence ; à la connexion, un échec est le plus souvent
  une faute de frappe d'un agent connu, et un verrouillage de compte plus court ouvrirait un déni de service
  contre le personnel. Le verrou de connexion est temporaire (fenêtre glissante fixe), pas définitif. Pour
  l'aligner sur 3, il suffit de fixer `LOGIN_MAX_ATTEMPTS=3` (aucun changement de code).
- Sémantique de `DELETE /templates/{id}` (superviseur) : l'appel **révoque** le client, suspend son compte
  et vide les octets des gabarits (`b""` et nonces à `NULL`, statut `revoked`) ; la ligne du gabarit et celle du
  client restent (pseudonyme et identité civile conservés, journal `template_revoked`). Ce n'est pas une
  suppression. La suppression complète d'un client (identité civile anonymisée, lien pseudonyme et secret
  TOTP supprimés) passe uniquement par `DELETE /clients/{id}`.
- Suppression d'un client (`DELETE /clients/{id}`, superviseur) : gabarits, lien pseudonyme et secret
  TOTP supprimés, identité civile anonymisée, ligne `clients` conservée (statut `deleted`) pour les clés
  étrangères et le journal d'audit, qui reste sans donnée personnelle. Pas d'effacement des
  transactions ; pas de rectification de l'identité civile.
- Connexions du personnel (E3-3) : chaque tentative **réserve** une unité sur
  le quota de l'IP (20) puis sur celui du compte (5), par fenêtre fixe
  `LOGIN_WINDOW_SECONDS`, **avant** la vérification du mot de passe (atomique :
  pas de course pendant Argon2). Un succès remet le compte à zéro et **rembourse**
  seulement l'unité d'IP de cette requête (`refund`) : les échecs d'une IP ne sont
  jamais effacés, même par un compte valide (anti-spraying). Un 429 `rate_limited`
  porte l'en-tête `Retry-After` (secondes).
- Derrière nginx (ou tout proxy), lancer uvicorn avec
  `--proxy-headers --forwarded-allow-ips=<IP du proxy>` pour que `request.client.host`
  soit l'IP vue par nginx ; sinon toute l'agence partage l'IP du proxy pour le
  limiteur par IP. **Limite constatée en Docker Compose** : cette IP est celle de la passerelle du
  réseau Docker `edge` (proxy userland), pas celle du poste, et pour les quatre routes DAB le
  backend voit l'adresse du signer (qui ne propage pas l'IP du client) : les limiteurs par IP
  regroupent donc les postes. Les compteurs par compte, par défi, par session et par client
  restent la référence. Ne jamais mettre `--forwarded-allow-ips='*'` : `X-Forwarded-For`
  est falsifiable par le client. Le code ne lit pas cet en-tête lui-même.
- TLS est terminé par nginx (`deploy/nginx/`). Un listener distinct (8443 dans le conteneur,
  publié sur `127.0.0.1` seulement) exige un certificat client (mTLS) et ne relaie que les quatre
  routes DAB vers le signer ; le listener 443 n'exige pas de certificat client. Les certificats
  (AC client, certificat client valide, certificat d'une autre AC pour les essais négatifs) sont
  **de test uniquement** : `deploy/nginx/gen-mtls-certs.sh`, non versionnés. De vrais DAB
  demanderaient une PKI de production (AC protégée, certificat par DAB, révocation, rotation) ;
  ici rien de tel n'est fourni. Le mTLS s'ajoute à la signature HMAC, il ne la remplace pas : le
  DAB s'authentifie par signature HMAC (`X-ATM-*`), calculée par le signer
  (`deploy/atm-signer/`) qui détient le secret. Les liens internes (nginx -> signer, nginx -> backend,
  signer -> backend, backend -> PostgreSQL) sont en TLS vérifié (R-101 / S-052) avec une AC interne
  de test (`deploy/gen-internal-certs.sh`) : le HMAC reste l'authentification du DAB, le TLS
  protège la confidentialité et l'intégrité du lien, sans certificat client interne. Seul le port 80
  de nginx (redirection) reste en HTTP. `scripts/generate_test_certs.sh` produit des
  certificats de démonstration locaux ; le certificat client qu'il génère n'est
  utilisé nulle part (celui du mTLS vient de `gen-mtls-certs.sh`).
- Biométrie **synthétique** (aucun modèle appris, aucune donnée réelle, FAR/FRR/EER nuls sur le visage et la fusion, FAR 1,33 % pour l'empreinte, sur
  données synthétiques) ; PKI de **test** seulement (pas de révocation ni de rotation) ; pas de mTLS
  interne ; la chaîne de requête du DAB n'est pas signée (refusée en amont). Les points biométriques
  S-014 reste ouvert ; R-036, R-037, R-057 et S-050 sont traités au lot L1 (voir `AUDIT.md`).
- Les seuils biometrics restent des valeurs de démonstration : la sécurité
  applicative ne compense pas un détecteur non réel (voir
  `docs/security_handoff.md`).
