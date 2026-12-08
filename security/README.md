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
| `authentication/atm_auth.py` | Signature HMAC-SHA256 `atm_id \| timestamp \| nonce \| méthode \| chemin`, dérive d'horloge, nonce à usage unique. DAB inconnu et signature fausse : même erreur « Invalid ATM authentication », même calcul HMAC (E3-13). |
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
| `supervisor` | `enroll_client`, `view_clients`, `manage_templates`, `suspend_account`, `issue_approval` | `/enroll`, `/clients*`, `/accounts/{id}/suspend` et `/reactivate`, `PUT`/`DELETE /templates/{id}`, `/auth/approval` |
| `auditor` | `view_audit` | `/audit/events`, `/audit/integrity` **uniquement** |
| `admin` | `view_metrics` | `/metrics` **uniquement** (aucun accès aux clients, aux gabarits ni au journal) |
| tout rôle du personnel | — (jeton valide seulement) | `GET /auth/me`, `POST /auth/logout` (E3-6 : la session de l'appelant ; seules exceptions, explicites, au test de dérive) |

Un test (`backend/app/tests/test_rbac_http.py`) vérifie que chaque route du
personnel demande exactement la permission prévue : la matrice ne peut plus
dériver des gardes réels. Les deux seules exceptions, listées explicitement dans le
test, sont `/auth/me` et `/auth/logout` : elles ne portent que sur la session de
l'appelant et demandent un jeton valide, sans permission.

Révocation (E3-6) : le `jti` d'un jeton présenté à `/auth/logout` est enregistré dans
`revoked_tokens` jusqu'à l'expiration du jeton ; `get_actor` refuse alors ce jeton (401).
Le jeton d'approbation superviseur n'est pas concerné (voir les points non corrigés de
`docs/corrections_etudiants_2_3.md`).

## Variables d'environnement

Voir `.env.example` à la racine. Génération :

```bash
python -c "import secrets; print(secrets.token_urlsafe(48))"   # JWT_SECRET, AUDIT_HMAC_KEY, SECURITY_HMAC_KEY
python -m security.encryption.key_management                    # clé AES-256 base64
```

`ATM_KEYS` est un objet JSON `{"<atm_id>": "<secret de 32+ caractères>"}`.
Aucune clé DAB, aucun secret TOTP et aucune clé AES ne doit être livré au
navigateur ni commité.

## Tests

```bash
python -m pytest -q security/tests
```

Correspondance avec les fichiers demandés par la répartition du travail :

| Demandé | Livré |
|---|---|
| `test_authentication.py` | `test_jwt.py`, `test_password_hashing.py`, `test_atm_auth.py` |
| `test_encryption.py` | `test_encryption.py` |
| `test_anti_replay.py` | `test_anti_replay.py` |
| `test_transaction_security.py` | `test_transaction_integrity.py` |
| `test_rbac.py` | `test_rbac.py` |
| `test_audit.py` | `test_audit_chain.py` |
| — | `test_totp.py`, `test_rate_limiting.py` (non demandés) |

Les tests fixent eux-mêmes des clés jetables (voir `security/tests/conftest.py`) ;
le chiffrement réel est exercé, aucun mode « test-only » n'existe plus.

## Limites assumées

- Les nonces DAB et les compteurs de limitation vivent **en mémoire du
  processus**. Avec plusieurs réplicas, les remplacer par Redis ou une table
  PostgreSQL partagée ; sinon un rejeu peut passer d'un réplica à l'autre.
- La révocation des JWT repose sur le statut du compte (`users.status`) ;
  une liste de révocation par `jti` n'est pas implémentée.
- Connexions du personnel (E3-3) : chaque tentative **réserve** une unité sur
  le quota de l'IP (20) puis sur celui du compte (5), par fenêtre fixe
  `LOGIN_WINDOW_SECONDS`, **avant** la vérification du mot de passe (atomique :
  pas de course pendant Argon2). Un succès remet le compte à zéro et **rembourse**
  seulement l'unité d'IP de cette requête (`refund`) : les échecs d'une IP ne sont
  jamais effacés, même par un compte valide (anti-spraying). Un 429 `rate_limited`
  porte l'en-tête `Retry-After` (secondes).
- Derrière nginx (ou tout proxy), lancer uvicorn avec
  `--proxy-headers --forwarded-allow-ips=<IP du proxy>` pour que `request.client.host`
  soit l'IP réelle du poste ; sinon toute l'agence partage l'IP du proxy pour le
  limiteur par IP. Ne jamais mettre `--forwarded-allow-ips='*'` : `X-Forwarded-For`
  est falsifiable par le client. Le code ne lit pas cet en-tête lui-même.
- TLS/mTLS est terminé par le proxy ; `scripts/generate_test_certs.sh` fournit
  seulement des certificats de démonstration locaux.
- Les seuils biometrics restent des valeurs de démonstration : la sécurité
  applicative ne compense pas un détecteur non réel (voir
  `docs/security_handoff.md`).
