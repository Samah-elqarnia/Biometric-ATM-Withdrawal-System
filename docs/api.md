# Contrat HTTP — backend simulé (étudiant 2 + sécurité étudiant 3)

Toutes les routes utilisent la **même** base PostgreSQL ; aucun frontend
n'accède directement aux tables. Depuis `v0.3-securite`, plus aucune route ne
répond 503 « sécurité non intégrée » : l'authentification est réelle et
échoue en **401/403**.

## Rôles et permissions (qui lit quoi)

| Rôle | Permissions (`security/authorization/roles.py`) | Routes |
|---|---|---|
| `agent` | `enroll_client`, `view_clients`, `execute_alternative` | `/enroll`, `/clients*`, `/withdrawals/alternative` (exécution, avec l'approbation d'un superviseur) |
| `supervisor` | `enroll_client`, `view_clients`, `manage_templates`, `suspend_account`, `issue_approval`, `identify_subject` | `/enroll`, `/clients*`, `/accounts/{id}/suspend` et `/reactivate`, `PUT`/`DELETE /templates/{id}`, `/auth/approval`, `POST /identify` (désactivée par défaut, `ENABLE_IDENTIFICATION`) |
| `auditor` | `view_audit` | `/audit/events`, `/audit/integrity` **uniquement** |
| `admin` | `view_metrics`, `view_config` | `/metrics`, `/admin/status` **uniquement** (aucun accès aux clients, aux gabarits ni au journal) |
| tout rôle du personnel | — (jeton valide seulement) | `GET /auth/me`, `POST /auth/logout` (E3-6 : la session de l'appelant ; seules exceptions, explicites, au test de dérive) |

`/auth/login` renvoie `role` parmi `agent`, `supervisor`, `auditor`, `admin`.
Sans jeton : `401 authentication_failed` ; mauvais rôle :
`403 {"code":"authorization_failed","message":"Permission '<permission>' required"}`.
Un DAB (requête signée) n'a accès à aucune route du personnel.

Déconnexion (E3-6) : après `POST /auth/logout`, le même jeton reçoit
`401 {"code":"authentication_failed","message":"Token is no longer valid"}` sur toute
route du personnel (y compris un second `/auth/logout`). Les autres jetons du même
utilisateur restent valables. La révocation est stockée en base (table
`revoked_tokens`, migration `0004`), donc survit à un redémarrage et vaut pour tous les
processus ; les lignes expirées sont supprimées lors des déconnexions suivantes. Un jeton
expiré reçoit lui aussi 401. Le portail appelle `/auth/me` au chargement pour connaître
le rôle, et `/auth/logout` à la déconnexion.

## Identités acceptées

| Source | Preuve | Routes |
|---|---|---|
| Personnel | `Authorization: Bearer <JWT>` (HS256, 15 min, révocable par `/auth/logout`) | `/enroll`, `/clients*`, `/accounts*`, `/templates*`, `/auth/approval`, `/auth/me`, `/auth/logout`, `/audit*`, `/metrics` |
| DAB | En-têtes `X-ATM-ID`, `X-ATM-Timestamp`, `X-ATM-Nonce`, `X-ATM-Signature` | `/auth/challenge`, `/verify`, `/auth/totp/verify`, `/withdrawals/authorize` |
| Superviseur | `X-Supervisor-Approval: <jeton lié à l'opération>` | `/withdrawals/alternative` |

Signature DAB : HMAC-SHA256 du texte
`atm_id \n timestamp \n nonce \n MÉTHODE \n chemin`, hexadécimal.
Dérive acceptée : `ATM_CLOCK_SKEW_SECONDS` (30 s) ; un nonce n'est accepté
qu'une fois. Aucun rôle, identifiant DAB ou approbation n'est lu depuis le
corps de la requête.

Échecs d'authentification du DAB (E3-13) : un identifiant de DAB inconnu et une
signature fausse donnent **la même réponse**,
`401 {"code":"authentication_failed","message":"Invalid ATM authentication"}`, après le
même calcul HMAC. Seuls les en-têtes absents (« Missing ATM authentication headers »),
un nonce ou un horodatage mal formé, une horloge hors dérive (401) et un nonce rejoué
(`409 replay_detected`) ont leur propre message ; ces contrôles ne dépendent pas du DAB
(le rejeu n'est testé qu'après une signature valide). Un DAB connu mais inactif répond
`403 ATM device is not active` après une signature valide.

Retraits : le DAB signe aussi la transaction exacte dans
`X-Transaction-Signature` (HMAC de l'empreinte client, compte, montant, défi,
session, clé d'idempotence, DAB). Un montant modifié en transit est refusé en
422 avant tout débit.

### Textes canoniques signés par le DAB (E3-11)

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

## Routes

| Route | Corps | Réponse | Accès |
|---|---|---|---|
| `POST /auth/login` | `{username,password}` | `{access_token,token_type,role,expires_in}` | public, limité par quota |
| `GET /auth/me` | — | `{user_id,username,role,expires_at}` ; `expires_at` = expiration du jeton présenté, ISO 8601 UTC (`"2026-12-08T19:48:16Z"`) ; jamais le hash, le jeton ni le `jti` | tout rôle du personnel |
| `POST /auth/logout` | — | `{status:"logged_out"}` ; le jeton présenté est révoqué jusqu'à son expiration | tout rôle du personnel |
| `POST /auth/approval` | `{client_id,account_id,amount,idempotency_key,cnie_checked}` | `{approval_token,operation_digest,expires_in}` | superviseur |
| `POST /auth/totp/verify` | `{session_id,code}` | `{session_id,verified}` | DAB + session vérifiée |
| `POST /enroll` | multipart: `first_name,last_name,cnie,phone,email,consent,face_image,fingerprint_image` | 201 `{status,message,client_id,totp_uri}` | agent |
| `POST /auth/challenge` | `{identifier,amount}` | `{challenge_id,nonce,client_id,account_id,amount,expires_at}` | DAB authentifié ; le solde et le plafond sont contrôlés ici (`409 insufficient_balance` / `daily_limit_exceeded`), avant toute biométrie |
| `POST /verify` | multipart: `client_id,challenge_id,face_image,fingerprint_image` | `{verification_id,decision,totp_required}` | DAB + défi |
| `POST /withdrawals/authorize` | `{session_id,challenge_id,client_id,account_id,amount,idempotency_key}` | `{transaction_id,status,amount}` | DAB + signature de transaction + session |
| `POST /withdrawals/alternative` | `{client_id,account_id,amount,idempotency_key,cnie_checked,motif?}` (`motif` facultatif, 200 car. max., journalisé, hors empreinte d'approbation) | `{transaction_id,status,amount}` | agent (strict) + approbation superviseur liée et **à usage unique** (`403 approval_reused` à la seconde présentation) |
| `GET /clients?limit=&offset=`, `GET /clients/{id}` | — (`limit` 1-200 facultatif, sans limite par défaut ; `offset` ≥ 0) | identité, consentement, statut + `account_id,account_number,account_status,balance,daily_limit,template_id,template_status` (`null` sans compte/gabarit ; montants en chaîne `"1500.00"` ; dates ISO 8601 UTC terminées par `Z`) ; **la liste masque `cnie`, `phone` et `email`** (`******01`, `*******00`, `f***@example.test`), le détail les rend en clair ; **aucun gabarit, nonce ni `subject_id`** | agent, superviseur |
| `GET /clients/{id}/transactions?limit=&offset=` | — (`limit` 1-200, défaut 50 ; `offset` ≥ 0) | `[{id,amount,type,status,atm_id,created_at}]`, du plus récent au plus ancien ; 404 si client inconnu | agent, superviseur |
| `POST /accounts/{id}/suspend`, `/reactivate` | — | `{status}` | superviseur |
| `PUT /templates/{id}` | multipart: `face_image,fingerprint_image` | `{status:"updated"}` | superviseur |
| `DELETE /templates/{id}` | — | `{status:"revoked"}` ; gabarits effacés | superviseur |
| `DELETE /clients/{id}` | — | `{status:"deleted"}` ; gabarits, lien pseudonyme et secret TOTP supprimés, identité anonymisée (ligne conservée, statut `deleted`), idempotent ; 404 `client_not_found` si inconnu | superviseur |
| `GET /audit/events?limit=&offset=` | — | événements signés, ordre d'append | **auditeur** |
| `GET /audit/integrity` | — | `{valid,checked,broken_event_id,reason}` ; 503 `security_misconfigured` sans `AUDIT_HMAC_KEY` | **auditeur** |
| `GET /metrics` | — | évaluation synthétique hors production | admin, `ENABLE_EVALUATION_METRICS=1` |
| `GET /metrics/real` | — | résultats réels publiés (`biometrics/evaluation/results/metrics_real.json`) : `face` et `fingerprint` seulement, `fusion.measured=false` avec les bornes de la décision ET | admin, `ENABLE_EVALUATION_METRICS=1` |
| `POST /identify` | multipart: `face_image,fingerprint_image` (comme `/verify`, sans `client_id`) | 200 `{pseudonym,score}` (pseudonyme `subject_id` et score fusionné, rien d'autre, jamais de liste) ; 404 `no_match` si aucun gabarit actif n'atteint les seuils existants (visage, empreinte, fusion), quel que soit le nombre de candidats ; 429 `rate_limited` + `Retry-After` (5/min par utilisateur) ; **désactivée par défaut** : sans `ENABLE_IDENTIFICATION=1` toute requête reçoit 404 `not_found` « Route not found » (avant l'authentification, comme un chemin inconnu) ; jamais relayée côté DAB (`/api/atm/identify` : 404) ; audit `identify_attempt` / `identify_match` sans donnée personnelle ni biométrique ; risque : voir `security/README.md` | **superviseur** |
| `GET /admin/status` | — | état technique en lecture seule : `{version,thresholds{face,fingerprint,fusion,fusion_weight},rate_limits{login_max_attempts,login_window_seconds},features{ENABLE_IDENTIFICATION,FACE_DETECTION("off"/"required"/"invalid")},database("ok"/"ko"),counts{active_clients,active_templates}}` ; ni secret, ni donnée personnelle, ni identifiant ; non relayé côté DAB | admin |

`totp_uri` n'est renvoyé **qu'une fois**, à l'enrôlement ; le secret est stocké
chiffré (AES-256-GCM, enveloppe `BTM1`) et n'est jamais relu en clair par une
route. Forme (E3-8) :
`otpauth://totp/Biometric%20ATM%20%28demo%29%3A<client_id>?secret=…&issuer=Biometric%20ATM%20%28demo%29&…`.
Le libellé du compte (affiché dans l'application d'authentification et encodé
dans le QR) est le `client_id` : **ni CNIE, ni nom, ni téléphone, ni email**.

**`verification_id` = `session_id`** : la valeur `verification_id` renvoyée par
`/verify` (décision `accepted`) est celle à envoyer comme `session_id` à
`/auth/totp/verify` puis à `/withdrawals/authorize` (et dans la signature de
transaction). Elle vaut `null` quand la décision est `rejected`.

**Montants** : dans toutes les réponses (`/auth/challenge`, `/withdrawals/*`,
`/clients*`), un montant est une **chaîne à 2 décimales** (`"1000.00"`), y
compris lors d'un rejeu idempotent. Les requêtes acceptent toujours un nombre ou
une chaîne (au plus 2 décimales).

## Second facteur

`verify` renvoie `totp_required=true` quand le montant atteint
`TOTP_THRESHOLD_DH`. Le retrait est alors refusé en `403 {code: "totp_required"}`
tant que `/auth/totp/verify` n'a pas validé un code pour **cette** session.
Un code déjà utilisé est refusé en 409. Le TOTP confirme une biométrie déjà
acceptée ; il ne compense jamais un rejet biométrique.

**Blocage** : 5 essais par minute et par session (429 `rate_limited`, `Retry-After`). Au 3ᵉ code
faux consécutif d'une session, la session est bloquée : `429 {code: "fallback_required"}` avec
`Retry-After` (même fenêtre que trois refus biométriques ; le client est orienté vers l'agence) et
événement d'audit `totp_session_locked`. Une session bloquée refuse aussi le bon code.

## Codes

- `401` JWT absent/invalide/expiré/révoqué, compte du personnel inactif, en-têtes DAB
  absents, DAB inconnu ou signature fausse, signature de transaction absente,
  approbation superviseur absente.
- `403` rôle sans permission, compte bancaire ou DAB inactif, liaison défi/session
  incorrecte, TOTP requis, approbation liée à une autre opération.
- `404` profil/compte/session absent.
- `409` doublon CNIE, plafond, solde, défi rejoué, nonce rejoué, code TOTP
  rejoué, transaction différente avec la même clé.
- `413` image > 10 Mo. `422` champ/image invalide, gabarit altéré
  (`TEMPLATE_INTEGRITY`), signature de transaction ne correspondant pas au corps.
- `429` quota de connexions ou de codes dépassé ; `fallback_required` (avec
  `Retry-After`) sur `/auth/challenge` et `/verify` quand le client a atteint
  `CLIENT_MAX_FAILED_VERIFICATIONS` échecs biométriques (voir « Limite d'essais »). `503` clé de sécurité absente
  ou malformée — jamais une autorisation.

## Comportements à connaître (phase 2)

- **Délai du défi (120 s, ré-vérifié).** Un défi (`expires_at`) vaut
  `CHALLENGE_TTL_SECONDS` secondes (défaut **120**). Biométrie (`/verify`), TOTP
  (`/auth/totp/verify`) et retrait (`/withdrawals/authorize`) doivent tenir dans
  ce délai : `/withdrawals/authorize` revérifie l'expiration du défi **et** de la
  session (180 s). La session de 180 s ne prolonge donc rien : c'est le défi qui
  borne l'ensemble du parcours tant que `CHALLENGE_TTL_SECONDS` ≤ 180 s ; au-delà, la session de 180 s ouverte à la vérification biométrique borne la suite. Valeurs acceptées : entier entre 1 et 86400. Passé ce délai : `409` (défi ou session expirés).
  `CHALLENGE_TTL_SECONDS` doit être un entier >= 1 (valeur lue à chaque émission
  de défi). Valeur invalide (non entière, 0, négative) : **pas de repli
  silencieux** ; `/auth/challenge` répond `500 {"detail":{"code":"server_misconfigured",
  "message":"Server misconfiguration"}}` et aucun défi n'est émis ; la variable est
  nommée dans le journal serveur uniquement.
- **Rejeu idempotent.** Dans `/withdrawals/authorize`, la clé d'idempotence est
  recherchée **avant** tout contrôle d'état (compte actif, défi/session
  consommés ou expirés, TOTP). Rejouer exactement la même requête (même DAB, défi,
  session, compte, client, montant, clé) renvoie la **première transaction**, sans
  nouveau débit, même si le compte a été suspendu ou le défi a expiré depuis. Une
  même clé avec une opération différente reste refusée en `409`.
- **Client suspendu.** `/auth/challenge` répond `404 client_not_found` pour un
  client suspendu, révoqué ou inconnu : réponses identiques, afin de ne pas
  permettre d'énumérer les clients depuis un DAB. Le code `client_not_active` du
  mapping d'erreurs n'est pas émis sur cette route. (Sur les routes qui
  connaissent déjà le client et le compte, un compte inactif donne `403`.)
- **`/docs`, `/redoc`, `/openapi.json`.** Servis par le backend par défaut. Avec
  `ENABLE_API_DOCS=0` (variable lue au démarrage), les trois routes répondent
  `404` ; les autres routes sont inchangées. Attention : le healthcheck du
  service `backend` dans `docker-compose.yml` et `scripts/smoke_test.py`
  interrogent `/openapi.json`. Désactiver la documentation exige d'adapter ce
  healthcheck (et d'utiliser un autre contrôle que le smoke test) ; Compose ne la
  désactive pas.

## Format des erreurs

Toutes les erreurs ont **une seule forme** (`backend/app/errors.py`) :

```json
{"detail": {"code": "insufficient_balance", "message": "Insufficient balance"}}
```

- `code` est stable et destiné au programme (le frontend décide sur `code`) ;
  `message` est un texte lisible, en anglais, inchangé par rapport à avant.
- Le statut HTTP est conservé, ainsi que les en-têtes (`WWW-Authenticate`,
  `Allow`, `Retry-After`…) **s'ils sont présents**. Les réponses de succès ne
  changent pas.
- Validation (422) : `code = "validation_error"`, `message = "Invalid request"`
  et `errors = [{loc, msg, type}]`. La valeur soumise (`input` de Pydantic) et
  `ctx` ne sont **jamais** renvoyées.
- Route inconnue (404 `not_found`), mauvaise méthode (405 `method_not_allowed`,
  avec `Allow`) et erreur interne inattendue (500 `internal_error`, sans détail)
  suivent la même forme.
- CORS (`CORS_ORIGINS`, facultatif) : un 500 inattendu (`internal_error`) revient
  **sans** `Access-Control-Allow-Origin` (`ServerErrorMiddleware` est à l'extérieur
  de CORS) ; en développement multi-origine, le navigateur affiche alors une erreur
  CORS. Le déploiement nginx, en même origine, n'est pas concerné.
- `docs/openapi.json` reste généré automatiquement ; le schéma
  `HTTPValidationError` y est ajusté (`errors.py`) pour décrire cette forme réelle
  des 422 (`detail` objet, `errors` sans `input` ni `ctx`).

Les codes `FACE_NOT_DETECTED` et `MULTIPLE_FACES` (`FACE_DETECTION=required`, défaut `off`) sortent
du module biométrique avec le même format `{"detail":{"code","message"}}` ; `docs/openapi.json` ne les
énumère pas (corps d'erreur non typés), il n'a donc pas changé.

Codes renvoyés. La plupart sont en `snake_case` ; certains sont en **MAJUSCULES**
(`INVALID_IMAGE`, `TEMPLATE_INTEGRITY`, `SECRET_INTEGRITY`…) parce qu'ils viennent
tels quels du module biométrique (étudiant 1) ou du chiffrement : ils ne sont pas
renommés, le frontend doit les comparer tels quels.

| Origine | Codes |
|---|---|
| Sécurité (étudiant 3, inchangés) | `authentication_failed` (401), `authorization_failed` (403), `replay_detected` (409), `integrity_failure` (422), `rate_limited` (429, aussi `/identify`), `security_misconfigured` (503, message toujours « Security service is not configured » : la variable manquante n'est écrite que dans les journaux du serveur, E3-7), `security_error` (400), `totp_required` (403), `TEMPLATE_INTEGRITY`, `SECRET_INTEGRITY` (422) |
| Biométrie (étudiant 1, inchangés) | `MODEL_ERROR`, `INVALID_IMAGE`, `LOW_IMAGE_QUALITY`, `FACE_NOT_DETECTED`, `MULTIPLE_FACES` (L1 : ces deux-là seulement si `FACE_DETECTION=required`), `FINGERPRINT_UNREADABLE`, `INVALID_TEMPLATE` (422) |
| Clients et enrôlement | `client_not_found` (404), `client_not_active` (403), `consent_required`, `cnie_required` (422), `cnie_already_enrolled` (409), `image_too_large` (413), `empty_image` (422), `server_misconfigured` (500, `DEMO_INITIAL_BALANCE` ou `CLIENT_*` invalide ; message générique « Server misconfiguration », la variable n'est nommée que dans le journal du serveur) |
| Comptes et gabarits | `account_not_found`, `template_not_found` (404), `account_not_active`, `no_active_template` (403), `client_revoked` (409) |
| Défi, session, DAB | `fallback_required` (429, avec `Retry-After`), `challenge_not_found`, `session_not_found` (404), `atm_not_active`, `challenge_binding_mismatch`, `totp_not_enrolled`, `totp_invalid` (code TOTP faux, distinct d'une signature DAB refusée) (403/401), `challenge_used_or_expired`, `session_used_or_expired` (409) |
| Retraits | `invalid_amount` (422), `insufficient_balance`, `daily_limit_exceeded`, `idempotency_key_reused`, `transaction_already_executed` (409), `transaction_binding_mismatch`, `supervisor_approval_required`, `separate_roles_required`, `approval_mismatch` (jeton d'approbation lié à une autre opération), `approval_reused` (jeton déjà consommé) (403) |
| Divers | `no_match` (404, `/identify`), `metrics_unavailable` (404), `metrics_not_published` (404, `/metrics/real` sans rapport publié), `validation_error` (422), `not_found` (404), `method_not_allowed` (405), `internal_error` (500) |
| Repli par statut (message inconnu) | `bad_request` 400, `authentication_failed` 401, `forbidden` 403, `not_found` 404, `method_not_allowed` 405, `conflict` 409, `payload_too_large` 413, `unsupported_media_type` 415, `invalid_request` 422, `rate_limited` 429, `internal_error` 500, `service_unavailable` 503, sinon `http_<statut>` |

## Limite d'essais biométriques par client

- Au plus `CLIENT_MAX_FAILED_VERIFICATIONS` (3) échecs biométriques par **client**,
  tous défis confondus, depuis le dernier succès. Une erreur de capture
  (`INVALID_IMAGE`, `LOW_IMAGE_QUALITY`, `FACE_NOT_DETECTED`, `MULTIPLE_FACES`, `FINGERPRINT_UNREADABLE`)
  compte comme un échec ; une erreur côté serveur (`TEMPLATE_INTEGRITY`,
  `SECRET_INTEGRITY`, `MODEL_ERROR`, 5xx…) ne compte pas. Un succès remet le compteur à zéro.
- Le seuil atteint : le défi en cours passe à `blocked`, puis `/auth/challenge` (et
  `/verify` sur un défi encore ouvert) répond
  `429 {"detail":{"code":"fallback_required","message":"Too many failed attempts: please visit a branch"}}`
  avec `Retry-After` (secondes). La réponse de succès de `/verify` ne change pas
  (aucun compteur, aucun score).
- Le blocage se lève `CLIENT_FAILED_WINDOW_SECONDS` (900 s) après le dernier échec,
  ou à la réactivation du compte par un superviseur. Le retrait de secours
  (`/withdrawals/alternative`) reste possible pendant le blocage.
- La limite de 3 essais **par défi** est conservée.

## Journal d'audit (`GET /audit/events`)

- `subject_id` est **toujours l'identifiant du client** (`clients.id`) pour les
  événements qui concernent un client (`enrollment_created`, `challenge_*`,
  `verification_*`, `totp_*`, `withdrawal_*`, `client_*`, `template_*`,
  `supervisor_approval_*`). Le pseudonyme biométrique
  (`biometric_templates.subject_id`) n'est **jamais** écrit dans le journal.
- Connexions du personnel (inchangées) : `staff_login` met l'utilisateur dans `actor_id`
  et laisse `subject_id` vide ; `staff_login_failed` met l'utilisateur (s'il existe) dans
  `subject_id` ; `staff_login_blocked` n'a pas de sujet. `staff_logout` (E3-6) met
  l'utilisateur dans `actor_id` et son rôle dans `detail` ; ni le jeton ni son `jti`.
- Limite d'essais : `verification_rejected`, `challenge_blocked` (detail = défi),
  `client_blocked` (seuil atteint), `challenge_refused_fallback_required` (actor = DAB)
  et `verification_refused_fallback_required` (detail = défi).
- Un retrait exécuté produit `withdrawal_executed` (DAB) ou `withdrawal_alternative`
  (secours), avec `detail` = id de la transaction. Avant le groupe G9, le retrait DAB
  s'appelait `withdrawal_withdrawal` : les événements déjà écrits dans une base
  existante gardent ce nom (journal en ajout seul, chaîné par HMAC).
- Un retrait refusé (DAB ou secours) produit `withdrawal_refused`, avec
  `detail = "<withdrawal|alternative>:<code d'erreur>:<id du défi ou clé d'idempotence>"`
  (ex. `withdrawal:insufficient_balance:<challenge_id>`), `actor_id` = DAB ou agent,
  sans montant ni score. Il est écrit après l'annulation de l'opération, dans sa
  propre transaction, sur la même chaîne HMAC.

## Séquence nominale

1. `POST /auth/login` (agent) → JWT.
2. `POST /enroll` (agent, JWT) → `client_id` + `totp_uri` remis au client.
3. `POST /auth/challenge` (DAB signé) → défi lié client/compte/montant/DAB.
4. `POST /verify` (DAB signé) → décision + `verification_id` (+ `totp_required`) ;
   `verification_id` sert ensuite de `session_id`.
5. Si nécessaire : `POST /auth/totp/verify` (DAB signé) avec le code.
6. `POST /withdrawals/authorize` (DAB signé + `X-Transaction-Signature`) →
   débit unique ; rejouer la même clé renvoie la même transaction.

Procédure de secours : l'agent appelle `/withdrawals/alternative` avec un jeton
`X-Supervisor-Approval` obtenu du superviseur pour **ces** paramètres exacts ;
toute modification du montant invalide l'approbation (403).

Le verrou PostgreSQL sur le compte protège le solde, le plafond journalier et
l'idempotence contre deux requêtes concurrentes
(`backend/app/tests/test_postgres_concurrency.py`).
