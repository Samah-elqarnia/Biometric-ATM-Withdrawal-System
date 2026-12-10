# Démonstration : retrait sans carte par authentification biométrique multimodale

Ce document permet de rejouer la démonstration du prototype sans avoir jamais utilisé le projet.
Tout est **fictif** : clients, comptes, soldes et retraits sont inventés, la biométrie est
**synthétique** (images de texture générées par le code du projet, ni vrais visages ni vraies
empreintes, aucun modèle de reconnaissance faciale), les certificats sont des **certificats de
test**. Ce prototype ne revendique aucune conformité réglementaire.

## Légende de vérification

Chaque résultat attendu porte l'une de ces mentions.

- **Vérifié (API)** : l'étape a été exécutée sur la pile Docker Compose réelle avec les mêmes
  appels HTTP que ceux des interfaces (curl, avec le certificat de test, via nginx), le
  9 décembre 2026. Les codes HTTP et les réponses indiquées sont ceux qui ont été observés.
- **Vérifié (tests)** : étape couverte par la suite `tests/integration/`, exécutée pour ce document.
- **Non vérifié (navigateur)** : l'étape se fait dans l'interface web ; aucun navigateur n'a été
  piloté pour ce document. Les libellés des écrans proviennent du code source des interfaces, pas
  d'une observation à l'écran. Les actions sous-jacentes (appels API) sont, elles, vérifiées.

## 1. Prérequis

- Linux (ou tout poste où le shell `bash` et Docker fonctionnent), avec :
  - Docker et Docker Compose v2 (`docker compose`), l'utilisateur pouvant lancer `docker` ;
  - `openssl` et `curl` ;
  - Python 3.12 avec un environnement `.venv` à la racine du dépôt (pour générer les captures
    synthétiques, calculer un code TOTP et lancer les tests d'intégration) ; sa création est
    décrite dans `backend/README.md` (`python -m pip install -r biometrics/requirements.txt -r
    backend/requirements.txt -r security/requirements.txt` puis `python -m pip install -e .`) ;
  - un navigateur récent pour les interfaces web.
- Les ports **8443** (HTTPS) et **8081** (HTTP) libres sur `127.0.0.1`.
- Un accès Internet n'est utile que pour construire les images Docker la première fois.

Vérification rapide :

```bash
docker --version && docker compose version && openssl version && curl --version | head -1
ss -ltn | grep -E ':(8443|8081)\b' || echo "ports 8443 et 8081 libres"
```

Toutes les commandes se lancent **depuis la racine du dépôt** (`Biometric-ATM-Withdrawal-System`).
Si le chemin contient des espaces, mettez-le entre guillemets lors du `cd`.

## 2. Configuration

### 2.1 Secrets de test (`.env`)

```bash
deploy/gen-env.sh
```

Le script crée `.env` (mode 600, ignoré par git) avec des secrets aléatoires locaux et jetables.
Il n'affiche aucun secret et refuse d'écraser un `.env` existant (`--force` le remplace ; il faut
alors aussi réinitialiser la base, voir section 10). Paramètres de démonstration écrits dans
`.env` : `PUBLIC_HTTPS_PORT=8443`, `PUBLIC_HTTP_PORT=8081`, `TOTP_THRESHOLD_DH=1000`,
`DEMO_INITIAL_BALANCE=5000.00`, `ENABLE_EVALUATION_METRICS=0`, `SEED_MODE=first`.

### 2.2 Certificats de test

```bash
deploy/nginx/gen-certs.sh
```

Crée `deploy/nginx/certs/` (`ca.crt`, `server.crt`, `server.key`, ignorés par git) ; si les
certificats existent déjà, le script le dit et ne fait rien (`FORCE=1` pour les régénérer). Le
navigateur doit approuver `deploy/nginx/certs/ca.crt` (voir section 11) ; les commandes curl de ce
document utilisent `--cacert deploy/nginx/certs/ca.crt`, jamais `-k`.

## 3. Lancement

```bash
docker compose config --quiet            # validation statique (n'affichez jamais « docker compose config » : il montre les secrets)
docker compose up -d --build             # premier lancement : plusieurs minutes (construction des images)
docker compose ps                        # attendre : db, backend, atm-signer, nginx « healthy » ; migrate « Exited (0) »
```

Le projet Compose s'appelle `atmdemo`. Le service `migrate` applique les migrations Alembic puis,
**au premier démarrage seulement**, le seed. Contrôle optionnel de bout en bout (nginx, signer,
backend, refus, secours, audit, isolation réseau) :

```bash
deploy/compose-smoke.sh
```

Le script affiche en fin d'exécution le nombre de contrôles réussis et échoués ; il retourne 0 si aucun n'échoue. Le total a augmenté depuis la première rédaction de ce document (74 contrôles à l'époque) : relancer le script pour obtenir le chiffre courant.

## 4. Données fictives et URL

Le seed crée le DAB fictif `DEMO-ATM` et quatre comptes du personnel : `agent1`, `supervisor1`,
`auditor1`, `admin1`. **Aucun client n'existe au départ** : on les crée par l'enrôlement
(scénario 1 et 2). Un compte bancaire fictif est créé avec chaque client : solde initial
**5000.00 DH**, plafond **2000.00 DH par jour** (cumul des retraits acceptés du jour, UTC).

| Interface | URL |
|---|---|
| Portail agence | <https://localhost:8443/agency/> |
| DAB simulé | <https://localhost:8443/atm/> |
| HTTP | <http://localhost:8081/> : redirection 301 vers HTTPS |

### Identifiants de test

Les quatre comptes du personnel partagent un mot de passe de test, valeur de
`SEED_STAFF_PASSWORD` dans `.env`. Il n'est écrit nulle part dans ce document. Pour le lire sur
votre poste :

```bash
grep -m1 '^SEED_STAFF_PASSWORD=' .env | cut -d= -f2-
# ou : deploy/gen-env.sh --show-demo-credentials  (affiche aussi les noms de comptes)
```

N'affichez ni ne photographiez cette valeur pendant une capture d'écran.

| Compte | Rôle | Écrans du portail |
|---|---|---|
| `agent1` | agent | tableau de bord, clients, enrôlement, retrait de secours |
| `supervisor1` | superviseur | clients, enrôlement, suspension, approbation du secours |
| `auditor1` | auditeur | journal d'audit (lecture seule) et intégrité |
| `admin1` | administrateur | métriques (désactivées par défaut) |

## 5. Fixtures synthétiques : origine et génération

Les « photos » de la démonstration sont des PNG 128 x 128 en niveaux de gris produits par la
fonction `generate_capture` de `biometrics/evaluation/experiments.py` (étudiant 1) : une texture de
base déterminée par une graine d'identité (pour l'empreinte : un champ de crêtes sinusoïdal orienté, avec orientation et fréquence propres à l'identité, exigé par le contrôle qualité des crêtes), plus un bruit déterminé par une graine de capture. Les graines sont celles des essais de l'évaluation (A et B : deux premières identités de la partie test, enrôlement = capture 0, retrait = capture 1 ; « inconnu » : dernière identité de test) ; l'ancien choix (101, 102, 155) tombait, pour le client A, dans la queue de la distribution (empreinte 0.8803 < Te). Deux
captures de la **même** identité se ressemblent (score élevé), deux identités différentes non.
Aucune donnée personnelle ni jeu de données externe n'intervient. Le script
`deploy/make-demo-fixtures.py` les écrit sans modifier ce code :

```bash
PYTHONDONTWRITEBYTECODE=1 .venv/bin/python deploy/make-demo-fixtures.py
# autre dossier : ... deploy/make-demo-fixtures.py /chemin/dossier
```

Par défaut les fichiers vont dans le dossier temporaire du système
(`/tmp/atm-demo-fixtures` sous Linux), hors du dépôt ; `*.png` est de toute façon ignoré par git.
Les fichiers sont identiques à chaque exécution (graines fixes). **Vérifié** : le script écrit
10 fichiers (code de retour 0).

| Fichiers (`..._visage.png` et `..._empreinte.png`) | Graine d'identité | Usage |
|---|---|---|
| `clientA_enrolement_*` | 120 (indice 20 de l'évaluation, capture 0) | enrôlement du client A |
| `clientA_retrait_*` | 120 (capture 1) | retrait du client A (même identité : acceptation attendue) |
| `clientB_enrolement_*` | 121 (indice 21, capture 0) | enrôlement du client B |
| `clientB_retrait_*` | 121 (capture 1) | retrait du client B (acceptation attendue) |
| `inconnu_*` | 139 (indice 39, capture 1) | identité différente : refus attendu |

**Détection de visage (`FACE_DETECTION`).** Ces « photos » sont des textures : un vrai détecteur
n'y trouve aucun visage. La détection (cascade Haar OpenCV, R-057) est donc **désactivée par
défaut** (`FACE_DETECTION=off`, visible dans `GET /admin/status`, `features.FACE_DETECTION`) et la
démonstration fonctionne telle quelle. Avec `FACE_DETECTION=required` toutes les captures de ce
tableau sont refusées (422 `FACE_NOT_DETECTED`) : ce mode est réservé à des photos réelles, avec un seul
visage (deux visages : 422 `MULTIPLE_FACES`). Le gabarit visage est `face-lbphog-v1` ; les gabarits
enrôlés avant le lot L1 (`face-demo-v1`) sont invalides et doivent être ré-enrôlés. Seuils démo :
Tv = 0.9781, Te = 0.9072, Tf = 0.9378 (scores visage compressés près de 1, voir
`biometrics/README.md`).

Dans les fenêtres de sélection de fichiers des interfaces, ouvrez ce dossier. Ne téléversez jamais
de vraie photo ni de vraie empreinte.

## 6. Paramètres et montants

| Paramètre | Valeur | Origine |
|---|---|---|
| Solde initial d'un nouveau client | 5000.00 DH | `DEMO_INITIAL_BALANCE` |
| Plafond journalier | 2000.00 DH (cumul des retraits acceptés du jour) | seed/enrôlement du backend |
| Seuil TOTP | 1000 DH : montant **supérieur ou égal** à 1000.00 exige un TOTP ; 999.99 n'en exige pas | `TOTP_THRESHOLD_DH` |
| Montants de la démonstration | 500.00, 1000.00, 600.00 (rejeté par le plafond), 300.00 (secours), 100.00 et 200.00 (refus) | |
| Durée du défi de retrait | 120 s | backend |
| Session de vérification (avant TOTP/autorisation) | 180 s | backend |
| Échecs biométriques avant orientation agence | 3 par client, blocage 900 s après le dernier | `CLIENT_MAX_FAILED_VERIFICATIONS`, `CLIENT_FAILED_WINDOW_SECONDS` |
| Durée du JWT du personnel | 15 min, sans refresh | `JWT_TTL_SECONDS` |
| Jeton d'approbation du superviseur | 120 s | `APPROVAL_TTL_SECONDS` |
| Format des montants | chaînes à deux décimales (`"500.00"`) | contrat API |

Le défi de 120 s laisse peu de temps pour choisir des fichiers à la main : enchaînez
rapidement les étapes du DAB après avoir saisi le montant, ou recommencez (message de défi expiré).

## 7. Scénarios

Deux clients fictifs sont utilisés : **A** (CNIE `DEMO-A1`, prénom Alice) pour les scénarios 3, 4
et 5 ; **B** (CNIE `DEMO-B1`, prénom Bob) pour les scénarios 6 et 7. Utilisez des CNIE fictives
de ce type, jamais une vraie. Ordre à respecter : le compteur d'échecs du scénario 6 doit
partir d'un client sans refus récent.

Avant de commencer : générer les fixtures (section 5) et lire le mot de passe du personnel
(section 4).

### Scénario 1. Connexion agent, création du client, consentement

Portail : <https://localhost:8443/agency/>.

1. Écran « Portail agence » : identifiant `agent1`, mot de passe de test, « Se connecter ».
2. Tableau de bord, lien « Enrôler un client » (ou menu « Enrôlement »).
3. Écran « Enrôlement : identité du client (étape 1 sur 2) » : Nom `Demo`, Prénom `Alice`, CNIE
   `DEMO-A1`, Téléphone `0600000000`, E-mail `demo@example.test`.
4. Lire le bloc d'information au client. **Les deux cases ne sont pas précochées** : cocher le
   consentement explicite du client et « J'ai vérifié la CNIE du client ». Sans le consentement,
   le formulaire refuse de continuer.

Équivalent API (appel isolé, sans la case « CNIE vérifiée » qui n'est qu'un garde-fou
d'interface) :

```bash
CA=deploy/nginx/certs/ca.crt
PW=$(grep -m1 '^SEED_STAFF_PASSWORD=' .env | cut -d= -f2-)
curl -sS --cacert $CA -X POST -H 'Content-Type: application/json' \
  -d "{\"username\":\"agent1\",\"password\":\"$PW\"}" https://localhost:8443/api/auth/login
```

Résultats attendus :

- Connexion : HTTP 200, réponse `access_token`, `expires_in`, `role`, `token_type`. Le portail lit
  ensuite l'identité et le rôle (`agent`) par `GET /api/auth/me` (200, avec `expires_at`).
  **Vérifié (API)**. Affichage du tableau de bord : **Non vérifié (navigateur)**.
- Enrôlement sans consentement (`consent=false`) : HTTP 422, code `consent_required`.
  **Vérifié (API)**.
- Mauvais mot de passe : HTTP 401 ; au-delà de 5 échecs pour un compte, blocage temporaire
  (voir section 11).

### Scénario 2. Enrôlement du visage et de l'empreinte

1. Suite du scénario 1 : « Continuer vers la capture biométrique ».
2. Écran « Enrôlement : captures biométriques (étape 2 sur 2) » : « Image du visage » =
   `clientA_enrolement_visage.png`, « Image de l'empreinte » = `clientA_enrolement_empreinte.png`.
3. « Enrôler le client ».
4. Une fenêtre « Second facteur du client (TOTP) » affiche un **QR code, une seule fois** : le
   scanner avec une application d'authentification (téléphone) puis « J'ai remis le code au client :
   fermer ». Il ne sera plus jamais consultable (ni à l'écran, ni sur la fiche).
5. Répéter les scénarios 1 et 2 pour le client B (`DEMO-B1`, `Bob`, fichiers `clientB_enrolement_*`).
   Il n'est pas nécessaire de scanner son QR.

Résultats attendus :

- `POST /api/enroll` : HTTP 201 `{"client_id", "status":"success", "message", "totp_uri"}`.
  **Vérifié (API)**.
- Fiche client : statut `active`, solde `5000.00`, plafond `2000.00`, gabarit présent.
  **Vérifié (API)** pour les valeurs ; affichage de la fiche **Non vérifié (navigateur)**.
- Même CNIE réenrôlée : HTTP 409 (**Vérifié (API)** par `deploy/compose-smoke.sh` ; le code
  `cnie_already_enrolled` est celui documenté dans le README du portail, non relevé ici). Après un enrôlement réussi, si la réponse est perdue le QR ne
  peut plus être affiché.
- Gabarits chiffrés en base, aucun score ni gabarit renvoyé : **Vérifié (tests)** par
  `tests/integration/test_a_enrolement.py` (voir scénario 9 pour la commande).
- Affichage du QR et scan par une application d'authentification : **Non vérifié (navigateur et
  téléphone)**.

**Variante sans téléphone** (pour obtenir un code TOTP sans scanner le QR) : enrôler un client par
l'API et calculer son code avec le module TOTP du projet, sans jamais afficher le secret. Le script
suivant crée un client `DEMO-C1` (avec les images du client A, car le contrôle porte sur
l'identité des images) et affiche le code TOTP courant ; l'URI contenant le secret n'est écrite que
dans un dossier temporaire privé, supprimé à la fin. **Vérifié (API)** : enrôlement 201, code à
6 chiffres affiché.

```bash
CA=deploy/nginx/certs/ca.crt; FX=/tmp/atm-demo-fixtures
WORK=$(mktemp -d); chmod 700 "$WORK"; trap 'rm -rf "$WORK"' EXIT
PW=$(grep -m1 '^SEED_STAFF_PASSWORD=' .env | cut -d= -f2-)
TOKEN=$(curl -sS --cacert $CA -X POST -H 'Content-Type: application/json' \
  -d "{\"username\":\"agent1\",\"password\":\"$PW\"}" https://localhost:8443/api/auth/login \
  | .venv/bin/python -I -c 'import json,sys;print(json.load(sys.stdin)["access_token"])')
curl -sS --cacert $CA -o "$WORK/enroll.json" -w 'enroll=%{http_code}\n' -X POST \
  -H "Authorization: Bearer $TOKEN" --form-string first_name=Carole --form-string last_name=Demo \
  --form-string cnie=DEMO-C1 --form-string phone=0600000000 --form-string email=demo@example.test \
  --form-string consent=true \
  -F "face_image=@$FX/clientA_enrolement_visage.png;type=image/png" \
  -F "fingerprint_image=@$FX/clientA_enrolement_empreinte.png;type=image/png" \
  https://localhost:8443/api/enroll
PYTHONPATH=. .venv/bin/python -W ignore -c '
import json, sys, urllib.parse as u
from security.totp.totp_service import totp
uri = json.load(open(sys.argv[1]))["totp_uri"]
print("code TOTP courant :", totp(u.parse_qs(u.urlparse(uri).query)["secret"][0]))' "$WORK/enroll.json"
```

Le code change toutes les 30 secondes. Comme l'URI n'est pas conservée après le script, cette
variante ne permet que de constater l'enrôlement et le calcul ; pour retirer 1000 DH par le DAB
(scénario 4), utilisez le téléphone, ou lancez le retrait par API dans le même script pendant le
défi (voir `deploy/compose-smoke.sh`, section 4, qui le fait de bout en bout).

### Scénario 3. Retrait nominal accepté (500.00 DH)

DAB : <https://localhost:8443/atm/>.

1. « Commencer ». Écran « Identification » : saisir la CNIE `DEMO-A1` (le champ accepte la CNIE ou
   l'identifiant client ; la saisie est masquée).
2. « Choisissez une opération » : « Retrait d'espèces ». « Montant du retrait » : **500 DH**.
3. « Vérification biométrique » : visage `clientA_retrait_visage.png`, empreinte
   `clientA_retrait_empreinte.png`, valider (dans les 120 s).
4. « Confirmation » : confirmer le retrait.

Résultats attendus :

- `POST /api/atm/auth/challenge` : 200 (`challenge_id`, `account_id`, `expires_at`, `nonce`),
  l'identifiant pouvant être la CNIE. **Vérifié (API)**.
- `POST /api/atm/verify` : 200 `{"verification_id", "decision":"accepted", "totp_required":false}`,
  sans score. **Vérifié (API)**.
- `POST /api/atm/withdrawals/authorize` : 200 `{"transaction_id","status":"accepted","amount":"500.00"}`.
  **Vérifié (API)**.
- Solde attendu : 4500.00 DH (5000.00 - 500.00, calcul ; la valeur 3500.00 observée après le
  scénario 4 le confirme). Valeur lue sur la fiche : **Vérifié (API)** après le scénario 4 seulement.
- Le navigateur n'envoie aucun en-tête `X-ATM-*` : le signer les ajoute. Écrans « Retrait accepté » :
  **Non vérifié (navigateur)**.

### Scénario 4. Retrait avec TOTP (1000.00 DH)

1. Même parcours que le scénario 3 pour le client A, montant **1000 DH** (seuil atteint).
2. Après l'acceptation biométrique, l'écran « Second facteur » demande un code à 6 chiffres :
   saisir le code courant de l'application d'authentification (QR du scénario 2).
3. Confirmer le retrait.

Résultats attendus (**Vérifié (API)**) :

- `/verify` : `decision: accepted`, `totp_required: true`.
- `/withdrawals/authorize` sans TOTP : HTTP 403, code `totp_required`.
- Code faux (`000000`) : HTTP 401 `authentication_failed`.
- Bon code : `POST /api/atm/auth/totp/verify` 200 `{"session_id","verified":true}`, puis
  autorisation 200, statut `accepted`.
- Solde du client A : 3500.00 DH.
- Un retrait de 999.99 DH n'exige pas de TOTP (`totp_required: false`).
- Plafond : un retrait supplémentaire de 600.00 DH le même jour (1500.00 + 600.00 > 2000.00) :
  HTTP 409, code `daily_limit_exceeded`.
- Codes TOTP expiré ou rejoué : **Vérifié (tests)** (`test_c04_totp_expire`,
  `test_c05_totp_reutilise`, voir scénario 9).
- Le TOTP ne remplace jamais une biométrie refusée (`test_c06`).
- Saisie du code dans l'écran : **Non vérifié (navigateur)**.

### Scénario 5. Refus d'une modalité incorrecte

Sur le client A, retrait de **100 DH** : fournir le **bon visage** `clientA_retrait_visage.png`
mais l'empreinte `inconnu_empreinte.png`. Puis recommencer avec `inconnu_visage.png` et la bonne
empreinte.

Résultats attendus :

- `/verify` : HTTP 200, `{"verification_id":null,"decision":"rejected","totp_required":false}`
  dans les deux cas : **les deux modalités doivent être acceptées** (visage, empreinte et score
  fusionné), un seul bon facteur ne suffit pas. **Vérifié (API)**.
- Aucun score n'est renvoyé ni affiché. Écran « Vérification refusée », solde inchangé.
  Écran : **Non vérifié (navigateur)**.
- Un succès ultérieur remet le compteur d'échecs du client à zéro.

### Scénario 6. Échecs répétés et orientation vers l'agence

Sur le client B, trois retraits successifs de **200 DH** avec `inconnu_visage.png` et
`inconnu_empreinte.png` (un nouveau défi à chaque tentative). Tentative suivante : nouveau défi.

Résultats attendus (**Vérifié (API)**) :

- Trois refus : HTTP 200, `decision: rejected`.
- Le défi suivant : HTTP **429**, `{"detail":{"code":"fallback_required","message":...}}` avec
  l'en-tête `Retry-After: 900`.
- Le DAB doit alors afficher « Rendez-vous à l'agence », arrêter le parcours et tout effacer, sans
  réessai automatique : **Non vérifié (navigateur)**.
- Les 429 `fallback_required` sont distincts du 429 `rate_limited` (limiteurs, section 11).

### Scénario 7. Retrait alternatif avec approbation du superviseur (300.00 DH)

Client B bloqué (scénario 6). Portail agence, session `agent1`.

1. Menu « Retrait de secours » (« Retrait de secours (sans biométrie) ») : choisir le client Bob
   (champ de recherche par nom puis « Client »), confirmer la vérification de la CNIE, Montant
   `300.00`, Motif libre (champ local au portail).
2. « Demander l'approbation du superviseur » : dans la fenêtre « Approbation du superviseur »,
   `supervisor1` saisit **ses** identifiants. Ils ne sont pas conservés par l'agent.
3. L'agent exécute le retrait de secours.

Résultats attendus (**Vérifié (API)**) :

- Retrait alternatif sans approbation : HTTP 401, `authentication_failed`.
- `POST /api/auth/approval` avec le JWT du superviseur : 200 `{"approval_token",
  "expires_in":120, "operation_digest"}` (jeton lié à l'opération exacte : client, compte, montant,
  clé d'idempotence, CNIE vérifiée) ; un agent obtient 403 sur cette route.
- `POST /api/withdrawals/alternative` avec le JWT de l'agent et l'en-tête
  `X-Supervisor-Approval` : 200 `{"transaction_id","status":"accepted","amount":"300.00"}`.
- Solde du client B : 4700.00 DH (5000.00 - 300.00).
- Répéter la même requête avec la même clé d'idempotence renvoie la même transaction (200), sans
  second débit (solde inchangé à 4700.00).
- Déroulement dans l'interface (fenêtre d'approbation, libellés, effacement des champs du
  superviseur) : **Non vérifié (navigateur)**.

### Scénario 8. Journal d'audit et intégrité

1. Se déconnecter (« Se déconnecter »), se connecter en `auditor1`.
2. « Journal d'audit (lecture seule) » : consulter les événements, filtrer par type.
3. Consulter la vérification d'intégrité de la chaîne.

Résultats attendus (**Vérifié (API)**, session après les scénarios 1 à 7) :

- `GET /api/audit/events?limit=200` : 200, 36 événements, champs `id`, `sequence`, `event_type`,
  `actor_id`, `subject_id`, `created_at`, `detail`, `hmac`. Types observés :
  `staff_login`, `staff_logout`, `enrollment_created`, `challenge_issued`, `verification_accepted`,
  `verification_rejected`, `totp_verified`, `totp_failed`, `withdrawal_executed`,
  `withdrawal_refused`, `client_blocked`, `challenge_blocked`,
  `challenge_refused_fallback_required`, `supervisor_approval_issued`,
  `supervisor_approval_used`, `withdrawal_alternative`.
- `GET /api/audit/integrity` : 200 `{"valid":true,"checked":36,"broken_event_id":null,"reason":""}`
  (le nombre d'événements dépend de votre déroulement).
- Un auditeur n'a pas accès aux clients : `GET /api/clients` renvoie 403
  (**Vérifié** par `deploy/compose-smoke.sh`).
- Les refus sont journalisés malgré le rejet de la transaction, et la chaîne détecte une altération
  contrôlée : **Vérifié (tests)** par `tests/integration/test_h_audit_donnees.py`.
- Affichage du tableau et du badge d'intégrité : **Non vérifié (navigateur)**.

### Scénario 9. Défi expiré ou réutilisé (tests du laboratoire)

Le rejet d'un défi expiré ne se provoque pas à la main de façon fiable (120 s, interfaces qui
effacent tout) : il est démontré par la suite d'intégration, qui force l'expiration en base
**de test jetable**. La pile doit être démarrée.

```bash
tests/integration/run.sh -k "test_c12 or test_c13 or test_c04 or test_c05" -v
# toute la suite (environ une minute, de préférence sur une pile neuve) :
tests/integration/run.sh
```

Résultat observé : `4 passed, 74 deselected`, code de retour 0 (**Vérifié (tests)**). Les tests :

| Test | Comportement démontré |
|---|---|
| `test_c12_defi_expire` | défi expiré avant `/verify` puis avant `/withdrawals/authorize` : 409 `challenge_used_or_expired`, solde inchangé |
| `test_c13_defi_reutilise` | défi réutilisé pour `/verify` ou une seconde autorisation : 409 `challenge_used_or_expired`, un seul débit |
| `test_c04_totp_expire` | code TOTP hors fenêtre : 401 |
| `test_c05_totp_reutilise` | code TOTP rejoué : 409 `replay_detected` |

Vous pouvez aussi constater le rejet d'un défi déjà utilisé à la main : après un `/verify` accepté,
renvoyer `/verify` avec le même `challenge_id` donne HTTP 409 `challenge_used_or_expired`
(**Vérifié (API)**).

## 8. Résumé des résultats attendus

| # | Scénario | Résultat clé | Statut |
|---|---|---|---|
| 1 | Connexion, client, consentement | login 200 ; 422 `consent_required` sans consentement | API vérifiée ; écrans : test e2e S1, S2 (`e2e/tests/parcours.spec.js`) |
| 2 | Enrôlement | 201, client `active`, solde 5000.00, QR TOTP une seule fois | API vérifiée ; écran : test e2e S3 (fenêtre TOTP affichée une fois, absente de la fiche) |
| 3 | Retrait nominal | `accepted`, 500.00, solde 4500.00 | API vérifiée ; écrans : test e2e S4 |
| 4 | Retrait avec TOTP | 403 `totp_required` puis 200 ; solde 3500.00 ; plafond 409 | API vérifiée ; écrans non vérifiés (aucun test e2e) |
| 5 | Modalité incorrecte | `rejected`, `verification_id: null`, aucun score | API vérifiée ; écran : test e2e S5a (refus sans score) |
| 6 | Échecs répétés | 3 refus, puis 429 `fallback_required`, `Retry-After: 900` | API vérifiée ; écran : test e2e S5a (« Rendez-vous à l'agence ») |
| 7 | Secours + superviseur | 401 sans approbation ; 200 `accepted` 300.00 ; solde 4700.00 | API vérifiée ; écrans : test e2e S5b |
| 8 | Audit et intégrité | `valid: true` | API vérifiée ; écrans non vérifiés (aucun test e2e) |
| 9 | Défi expiré/réutilisé | 409 `challenge_used_or_expired` | tests vérifiés (4 réussis) |

Les tests e2e (Playwright, `e2e/`, 8 tests) ne sont pas lancés par la CI ; leurs 17 captures sont dans `docs/captures/`. Le dépôt ne conserve pas de journal de leur exécution : la colonne « Statut » indique seulement quel test couvre l'écran. Procédure manuelle : `tests/integration/parcours_navigateur.md` (non exécutée à la main).

## 9. Fin de la démonstration

```bash
docker compose -p atmdemo down            # arrêt, données conservées (relance : docker compose up -d)
```

## 10. Réinitialisation

```bash
docker compose -p atmdemo down -v         # supprime conteneurs, réseaux ET volume du projet atmdemo
rm -f .env                                # optionnel : nouveaux secrets au prochain deploy/gen-env.sh
rm -rf /tmp/atm-demo-fixtures             # optionnel : fixtures (régénérables)
```

`-p atmdemo` limite l'action à ce projet : n'utilisez aucune commande de nettoyage global de
Docker, qui toucherait d'autres conteneurs de votre poste. Relancer `docker compose up -d` après
un `down -v` donne une base vierge : migrations et seed sont rejoués, **les clients de la
démonstration disparaissent**. Après un nouveau `deploy/gen-env.sh --force`, la réinitialisation
(`down -v`) est obligatoire (nouveau mot de passe du personnel et nouvel identifiant du DAB).

## 11. Dépannage

- **Certificat non approuvé** : certificat de test. Importez `deploy/nginx/certs/ca.crt` comme
  autorité de confiance du navigateur, ou acceptez l'avertissement pour cette seule session. Avec
  curl : `--cacert deploy/nginx/certs/ca.crt`. Le DAB exige HTTPS (ou localhost) : il détecte son
  absence avant de créer un défi.
- **Ports occupés** (`address already in use`) : changer `PUBLIC_HTTPS_PORT` et
  `PUBLIC_HTTP_PORT` dans `.env`, puis `docker compose up -d` ; adapter les URL de ce document.
  Sur certains postes, un autre outil occupe déjà 8443 ou 8081.
- **429 `rate_limited`** (JSON `{"detail":{"code":"rate_limited",...}}`) : limiteur de nginx
  (30 requêtes par minute sur la connexion, rafale 10) ; attendre quelques secondes. Le backend
  bloque aussi un compte après 5 échecs de connexion en 5 minutes. Les limiteurs sont **en
  mémoire** : `docker compose restart backend` les vide, puis `docker compose restart nginx`.
- **429 `fallback_required`** : normal après 3 refus d'un client (scénario 6), bloqué 900 s ; la
  réinitialisation complète ou le secours (scénario 7) permet de continuer. Un retrait nominal
  accepté remet le compteur à zéro, mais le client est bloqué avant d'y arriver.
- **nginx après recréation du backend** : nginx résout `backend` une seule fois au démarrage. Après
  toute recréation du service `backend` (changement de configuration, `up -d --build`), lancer
  `docker compose restart nginx`, sinon `/api/` répond 502.
- **Pile non neuve** : les tests d'intégration créent des clients et consomment des limiteurs ;
  une pile utilisée par plusieurs démonstrations peut atteindre les limites (connexions, solde,
  plafond journalier de 2000.00 DH par compte). Le plafond est par compte et par jour : un nouveau
  client repart de 2000.00. En cas de doute : `docker compose -p atmdemo down -v` puis relance.
- **Défi expiré (120 s)** ou session expirée (180 s) : recommencer le parcours du DAB.
- **JWT expiré (15 min)** : se reconnecter au portail (il n'y a pas de refresh et le recharger de
  la page demande aussi une nouvelle connexion).
- **`migrate` en échec** : `docker compose logs migrate` ; cause fréquente après
  `gen-env.sh --force` : réinitialiser (`down -v`).
- **`.env` ou certificats absents** : `docker compose` s'arrête avec un message explicite ; lancer
  `deploy/gen-env.sh` et `deploy/nginx/gen-certs.sh`.
- **Mot de passe de test inconnu** : relire la valeur dans `.env` (section 4). Si `.env` a été
  régénéré sans réinitialiser la base, le seed n'applique pas le nouveau mot de passe aux comptes
  existants : `down -v`.

## 12. Captures techniques à prendre ultérieurement

À prendre dans un navigateur approuvant le certificat de test. **Aucune capture n'a été prise pour
ce document.** Ne jamais montrer : JWT, mot de passe de test, QR code TOTP (un QR affiché est
exploitable), secret, clé, contenu de `.env`, onglet Réseau montrant un en-tête `Authorization`
ou `X-Supervisor-Approval`, ni données personnelles réelles (utiliser seulement les noms et CNIE
fictifs). Recadrer ou flouter l'identifiant interne des clients.

| # | Capture | Précaution |
|---|---|---|
| 1 | `docker compose ps` : db, backend, atm-signer, nginx healthy ; migrate sorti (0) | aucun secret dans cette sortie |
| 2 | Écran de connexion du portail, adresse en HTTPS (cadenas ou avertissement de certificat de test) | ne pas saisir le mot de passe devant la caméra |
| 3 | Formulaire d'enrôlement : bloc d'information, case de consentement **non cochée** puis cochée | données fictives uniquement |
| 4 | Fiche client après enrôlement : statut actif, solde 5000.00, plafond 2000.00 | CNIE tronquée affichée par le portail |
| 5 | Fenêtre TOTP | **ne pas capturer le QR** : capturer l'écran après sa fermeture (« ne sera plus consultable ») |
| 6 | DAB : écran « Montant du retrait », écran « Confirmation », « Retrait accepté » | pas de saisie de CNIE visible (la saisie est masquée) |
| 7 | DAB : écran « Second facteur » pour 1000 DH | ne pas montrer le code saisi ni le téléphone |
| 8 | DAB : « Vérification refusée » (modalité incorrecte), absence de score | |
| 9 | DAB : « Rendez-vous à l'agence » (3 refus) | |
| 10 | Portail : « Retrait de secours » et fenêtre d'approbation du superviseur, champs vides | ne pas capturer le mot de passe du superviseur |
| 11 | Fiche client B : transaction de secours 300.00, solde 4700.00 | |
| 12 | Journal d'audit (auditor1) et vérification d'intégrité « valide » | masquer les identifiants d'acteurs si nécessaire |
| 13 | Terminal : `tests/integration/run.sh -k "test_c12 or test_c13 or test_c04 or test_c05" -v` et tableau final | aucun secret n'est affiché |
| 14 | Terminal : `deploy/compose-smoke.sh` (bilan final) | contient une URL de test et de la sortie JSON d'intégrité, sans secret |
| 15 | Onglet Réseau du DAB : requêtes vers `/api/atm/...` sans en-tête `X-ATM-*` | masquer les en-têtes sensibles |
| 16 | Stockage du navigateur (Application) : `localStorage` et `sessionStorage` vides après connexion | |

## 13. Limites

- Biométrie **synthétique** : pas de vrai modèle facial (descripteur LBP+HOG ; détection de visage implémentée mais opt-in, non exercée par ces textures), pas de détection de vivacité, aucune
  validation représentative. Les résultats d'acceptation et de refus montrent le fonctionnement du
  système, pas sa précision.
- Aucune étape d'interface web n'a été exécutée dans un navigateur pour ce document : voir les
  mentions « Non vérifié (navigateur) ». Les procédures manuelles du lot de tests sont dans
  `tests/integration/parcours_navigateur.md`.
- Compteurs et nonces conservés en base (migration `0005`) : ils survivent à un redémarrage ; `STATE_STORE=memory` les remet en mémoire.
- Certificats de test ; liaisons internes (nginx, signer, backend, PostgreSQL) en TLS vérifié avec
  une AC interne de test (`deploy/gen-internal-certs.sh`, à lancer si `.env` existait déjà), sans
  mTLS interne ; mTLS externe sur le port 8444 pour les DAB.
- Clients, comptes et transactions fictifs. Ce document ne constitue ni une attestation de
  conformité réglementaire ni une autorisation d'une autorité de protection des données.
