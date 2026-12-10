# 03 — Sécurité et confiance numérique (étudiant 3)

Livrable : package `security/`, intégration backend (authentification, RBAC,
chiffrement, TOTP, audit), tests automatisés, OpenAPI, certificats de
démonstration. Branche `feature/securite`, tag `v0.3-securite`.

## 1. Périmètre et principe directeur

Le système est un prototype académique de retrait d'espèces par visage et
empreinte digitale. La sécurité applicative est intégrée de bout en bout, mais
elle **ne compense pas** les limites biométriques déclarées par l'étudiant 1
(détecteur non réel, seuils de démonstration, aucune preuve de vivacité). Le
principe retenu est le **fail-closed** : sans clé, sans jeton, sans signature
ou sans preuve de second facteur, l'opération est refusée ; aucun chemin ne
retombe silencieusement sur un mode non protégé.

Le périmètre couvre : authentification du personnel et du DAB, autorisation par
rôle, protection des gabarits, anti-rejeu, intégrité des transactions, second
facteur TOTP, limitation des tentatives, journal d'audit inviolable, et la
documentation de conformité (loi 09-08, CNDP, Privacy by Design).

## 2. Analyse des menaces et des risques

Méthode : STRIDE appliqué au parcours d'enrôlement et de retrait, complété par
les menaces propres à la biométrie (faux rejet, usurpation de présentation).
Chaque menace est reliée au contrôle qui la traite et à la preuve qui
l'établit ; le statut est honnête, y compris lorsqu'il est partiel.

| # | Menace | Scénario | Contrôle | Preuve | Statut |
|---|---|---|---|---|---|
| M1 | Fuite de la base | Vol d'un dump SQL, lecture des gabarits | AES-256-GCM, nonce 96 bits par modalité, clés hors base/Git, AAD liant sujet+modalité+version | `test_encryption.py`, `test_security_flow.py` (gabarit altéré → 422) | Traité |
| M2 | Usurpation du terminal | Faux DAB qui demande des retraits | Signature HMAC-SHA256 du texte `atm_id\ntimestamp\nnonce\nMÉTHODE\nchemin` (sauts de ligne), dérive 30 s, nonce à usage unique ; identifiant inconnu et signature fausse donnent la même erreur | `test_atm_auth.py`, smoke test (nonce rejoué → 409) | Traité |
| M3 | Rejeu de requête | Rejouer un défi, une vérification ou un retrait | Défi 120 s à usage unique (3 tentatives), nonce DAB, idempotence en base | `test_anti_replay.py`, smoke test | Traité |
| M4 | Altération en transit | Passer 500 DH à 5 000 DH entre vérification et débit | `X-Transaction-Signature` = HMAC de l'empreinte client/compte/montant/défi/session/clé/DAB | `test_transaction_integrity.py`, smoke test (montant modifié → 422) | Traité |
| M5 | Vol de jeton personnel | Réutiliser un JWT agent volé | HS256 15 min, claims obligatoires, rôle revérifié en base à chaque requête, compte inactif → 401 ; révocation par `jti` à la déconnexion (`/auth/logout`) | `test_jwt.py`, `test_rbac.py`, `test_logout.py` | Traité |
| M6 | Escalade de privilèges | Agent qui suspend un compte ou lit le journal | Matrice de permissions explicite, rôle inconnu = aucune permission | `test_rbac.py`, `backend/app/tests/test_rbac_http.py` (403 HTTP par rôle et par route) | Traité |
| M7 | Compromission du journal | Supprimer ou modifier une ligne d'audit | Chaîne HMAC couvrant l'événement précédent + ordre d'append `sequence`, clé hors base | `test_audit_chain.py` (altération, suppression, réordonnancement), `/audit/integrity` | Traité |
| M8 | Rejeu du second facteur | Réutiliser un code TOTP observé | Code lié à la session vérifiée, pas de temps persisté (`last_used_step`), rejeu → 409 | `test_totp.py`, smoke test | Traité |
| M9 | Force brute | Deviner un mot de passe ou un code | Argon2id, 5 tentatives / 5 min par compte, quota par IP qui ne compte que les échecs (`429` + `Retry-After`), journalisation du blocage | `test_password_hashing.py`, `test_rate_limiting.py` | Traité |
| M10 | Fuite d'information par l'API | Lire des scores, des gabarits ou un oracle temporel | Réponse limitée à `decision`/`verification_id`/`totp_required` ; aucun gabarit exposé ; travail constant sur identifiant inconnu | `test_security_flow.py`, `docs/api.md` | Traité |
| M11 | Usurpation de présentation | Photo du visage, doigt en silicone | Aucun contrôle de vivacité ; détecteur non réel | — | **Non traité** (déclaré) |
| M12 | Compromis de l'administrateur | Admin technique malveillant | Admin = configuration/services, pas d'accès aux données brutes ; pas de route de déchiffrement | `test_rbac.py` | Partiel (un admin reste privilégié) |
| M13 | Compromis de l'hôte | Lecture des variables d'environnement | Clés hors dépôt, mais en clair dans le processus | — | Partiel (HSM/KMS hors prototype) |

Les risques M11 à M13 sont repris en §14 (risques résiduels) et ne sont pas
présentés comme couverts.

## 3. Authentification

| Acteur | Mécanisme | Propriétés |
|---|---|---|
| Personnel | JWT HS256 (`/auth/login`) | 15 min, `exp/iat/iss/aud/sub/jti/typ` obligatoires, rôle revérifié en base à chaque requête ; `/auth/me` (utilisateur connecté), `/auth/logout` (révocation du `jti`) |
| DAB | HMAC-SHA256 sur `atm_id\ntimestamp\nnonce\nMÉTHODE\nchemin` (champs séparés par des sauts de ligne) | dérive 30 s, nonce à usage unique, signature liée à la route ; DAB inconnu et signature fausse : même réponse 401 |
| Superviseur | Jeton d'approbation séparé | lié à `operation_digest` (opération exacte), 2 min, rôle `supervisor` |
| Client | Biométrie + TOTP | jamais de jeton ; le second facteur ne remplace pas la biométrie |

Mots de passe : Argon2id (19 MiB, 2 passes, sel 16 octets) ; les empreintes
bcrypt existantes restent vérifiables et sont ré-hachées à la connexion
suivante. Un nom d'utilisateur inconnu consomme le même travail qu'un mot de
passe erroné (pas d'oracle temporel). Cinq tentatives par compte et par fenêtre
de 5 minutes (`429`), journalisées ; le quota par IP ne compte que les échecs.

## 4. Autorisation (RBAC)

Quatre rôles : `agent`, `supervisor`, `auditor`, `admin`. La matrice est explicite dans
`security/authorization/roles.py` ; un rôle inconnu ne possède aucune
permission. L'auditeur est le seul à lire le journal d'audit ; l'admin ne lit plus le
journal et n'a accès qu'à `/metrics`. Toutes les routes du personnel sont branchées sur
cette matrice. La procédure de secours exige **deux personnes distinctes** :
l'agent fournit la vérification CNIE, le superviseur contre-signe la même
opération ; réutiliser son jeton sur un autre montant échoue (403). Aucun rôle,
agent compris, ne peut consulter un gabarit en clair : aucune route ne les
renvoie.

## 5. Protection des données biométriques

- AES-256-GCM, nonce aléatoire de 96 bits **par chiffrement et par modalité**,
  nonce conservé dans `face_nonce` / `fingerprint_nonce`, version de clé dans
  `key_version`.
- AAD = `template \| subject_id \| modalité \| version` : un gabarit valide
  copié sur un autre sujet, ou une modalité échangée, échoue au contrôle de tag
  (`TEMPLATE_INTEGRITY`, 422).
- Clés uniquement en environnement, versionnées (`TEMPLATE_ENCRYPTION_KEYS`),
  rotation sans réécriture : une ancienne ligne reste lisible via sa version.
- Le mode « test-only » en clair a été **supprimé** ; aucun drapeau ne permet
  de revenir à des gabarits non chiffrés.
- Les images brutes ne sont jamais stockées ; les scores ne quittent pas le
  backend.
- Secret TOTP stocké chiffré (enveloppe `BTM1`), restitué une seule fois sous
  forme d'URI `otpauth://` à l'enrôlement.
- Révocation : gabarits effacés, client `revoked`, compte `suspended`.

## 6. Anti-rejeu et intégrité des transactions

- Défi à durée de vie courte (120 s), nonce unique, statut `issued/verified/
  consumed/blocked`, trois tentatives maximum ; et au plus 3 échecs par client, tous
  défis confondus, puis `429 fallback_required` sur `/auth/challenge` et `/verify`.
- La session lie client, compte, DAB, montant, défi et expiration ; toute
  divergence est refusée (403).
- Chaque retrait doit porter `X-Transaction-Signature` : HMAC de l'empreinte
  déterministe des champs qui déplacent de l'argent. Modifier le montant, le
  compte ou la session en transit casse la signature (422) **avant** tout débit.
- Idempotence en base : la même clé et les mêmes paramètres renvoient la
  transaction existante ; une clé réutilisée autrement renvoie 409.
- Verrou de ligne PostgreSQL sur le compte : deux requêtes concurrentes ne
  débitent qu'une fois (`test_postgres_concurrency.py`).

## 7. Second facteur (TOTP)

RFC 6238 implémenté sans dépendance externe (HMAC-SHA1, 30 s, 6 chiffres,
tolérance ±1 pas). Un code n'est accepté qu'une fois : le pas de temps utilisé
est persisté (`totp_secrets.last_used_step`) et un rejeu renvoie 409. Le TOTP
ne s'applique qu'après une **acceptation biométrique** et ne peut pas la
remplacer : un refus biométrique reste un refus, quel que soit le code fourni.

## 8. Journal d'audit inviolable

Chaque événement porte un HMAC-SHA256 calculé sur ses champs **et** le HMAC de
l'événement précédent, avec un ordre d'append monotone (`sequence`). La clé
n'est pas en base : un attaquant capable d'écrire des lignes ne peut pas
reconstruire une chaîne cohérente. `GET /audit/integrity` recalcule la chaîne
et désigne le premier événement rompu. Sont journalisés : connexions (succès,
échec, blocage), enrôlement, défis, décisions biométriques, blocages, TOTP
(valide, échec, rejeu), approbations émises et utilisées, retraits, suspension,
réactivation, mise à jour et révocation de gabarit. Ni image, ni gabarit, ni
secret, ni score n'est écrit dans le journal.

## 9. Privacy by Design, minimisation et conservation

| Principe (PbD) | Mise en œuvre dans le prototype | Limite |
|---|---|---|
| Proactif, non correctif | Menaces traitées en §2, tests écrits avec la fonctionnalité | Pas d'audit externe |
| Vie privée par défaut | Sans clés, les routes refusent de fonctionner (fail-closed) ; aucun mode permissif | — |
| Minimisation | Aucune image conservée, gabarits seuls, identité civile séparée du gabarit pseudonyme (`subject_links`) | Le pseudonyme reste lié au client côté base |
| Finalité | Retrait d'espèces simulé ; consentement obligatoire à l'enrôlement (`consent_at`) | Pas de registre de finalités formel |
| Sécurité de bout en bout | Chiffrement au repos, signatures en transit, journal chaîné, RBAC | TLS terminé par le proxy (non livré par l'étudiant 3) |
| Transparence | `docs/api.md` + OpenAPI décrivent les données échangées et les codes d'erreur | Pas de notice d'information client |
| Droit des personnes | Effacement par révocation (gabarits supprimés, compte suspendu) | Pas d'export de données ni de portail de droits |

Conservation : les gabarits vivent tant que le profil est actif ; la révocation
les efface. Les événements d'audit sont conservés sans donnée biométrique, ce
qui permet de tracer sans conserver d'identifiant biométrique. Aucune durée
légale n'est codée en dur : elle reste une décision d'exploitation à documenter
avant tout usage réel.

## 10. Analyse d'impact simplifiée (AIPD)

| Question | Réponse pour ce prototype |
|---|---|
| Traitement | Vérification biométrique 1:1 (visage + empreinte) pour autoriser un retrait simulé |
| Données | Gabarits biométriques chiffrés, identité civile, coordonnées fictives, journal d'événements, secret TOTP chiffré |
| Personnes | Clients fictifs créés en démonstration ; aucune personne réelle |
| Base de licéité | Consentement explicite recueilli à l'enrôlement (loi 09-08) ; prototype académique hors production |
| Nécessité / proportionnalité | Deux modalités exigées, aucun stockage d'image, accès restreint par rôle, scores jamais exposés |
| Risques élevés identifiés | Réidentification, fuite de gabarits, usurpation de présentation, faux rejets |
| Mesures | Chiffrement authentifié, clés hors base, journal chaîné, limitation des tentatives, séparation identité/gabarit |
| Risques résiduels | Usurpation de présentation non détectée, compromis de l'hôte, dépendance au proxy TLS |
| Conclusion | Traitement acceptable **pour une démonstration** avec données synthétiques uniquement ; toute mise en production exige déclaration CNDP, AIPD complète, preuve de vivacité et revue juridique |

## 11. Conformité : loi 09-08, CNDP, RGPD

La loi marocaine 09-08 relative à la protection des personnes physiques à
l'égard du traitement des données à caractère personnel encadre les données
biométriques comme données sensibles ; la CNDP en est l'autorité de contrôle.
Le prototype applique les exigences suivantes, sans prétendre à une conformité
juridique :

| Exigence | Application dans le code | Statut |
|---|---|---|
| Consentement préalable, explicite et éclairé | Champ `consent` obligatoire à `/enroll`, horodaté dans `clients.consent_at` | Implémenté |
| Finalité déterminée et légitime | Une seule finalité : authentifier un retrait simulé ; aucune réutilisation | Documenté |
| Proportionnalité et minimisation | Gabarits seuls, aucun stockage d'image, deux modalités justifiées | Implémenté |
| Sécurité et confidentialité | AES-256-GCM, HMAC, RBAC, audit chaîné, fail-closed | Implémenté |
| Durée de conservation | Jusqu'à révocation, qui efface les gabarits | Partiel (pas de purge planifiée) |
| Droits d'accès, de rectification, d'opposition | Mise à jour de gabarit et suppression via `/templates/{id}` ; pas de portail client | Partiel |
| Déclaration / autorisation CNDP | Non effectuée : aucun traitement réel, aucune donnée personnelle réelle | **Non réalisé** (hors périmètre académique) |

Si le traitement relevait du RGPD, s'ajouteraient : base légale art. 6 et
consentement explicite art. 9 pour les données biométriques, minimisation art.
5, AIPD art. 35 (déjà esquissée en §10), registre des activités de traitement et
notification des violations. Le prototype documente ces points mais ne les
industrialise pas.

## 12. Matrice exigences / contrôles / preuves

Exigences issues de la répartition (§5.2) et du sujet v2.0.0.

| Exigence | Contrôle | Preuve | Statut |
|---|---|---|---|
| JWT courte durée, mots de passe hachés | `jwt_handler.py`, `password_hashing.py`, `/auth/login` | `test_jwt.py`, `test_password_hashing.py` | Implémenté et testé |
| Rôles et permissions | `authorization/roles.py`, `permissions.py` | `test_rbac.py`, `backend/app/tests/test_rbac_http.py` (403 HTTP par rôle et par route) | Implémenté et testé |
| AES-256-GCM, nonce unique, intégrité | `encryption/aes_encryption.py`, `key_management.py` | `test_encryption.py`, gabarit altéré → 422 | Implémenté et testé |
| Clé hors base et hors Git | `TEMPLATE_ENCRYPTION_KEYS` en environnement, version de clé en base | `.env.example`, `security/README.md` | Implémenté |
| Authentification du DAB sans secret côté navigateur | HMAC + nonce dans `atm_auth.py` | `test_atm_auth.py`, smoke test | Implémenté et testé pour l'identité, la méthode et le chemin ; **partiellement implémenté** pour l'intégrité de la requête (corps et chaîne de requête non signés, voir §14) |
| TLS pour toutes les communications | Terminé par le proxy (nginx de l'étudiant 4) | `scripts/generate_test_certs.sh`, `deploy/` | **Partiel** (livré par l'étudiant 4) |
| Anti-rejeu : nonce, durée courte, usage unique | `challenge.py`, `nonce_manager.py` | `test_anti_replay.py`, `/auth/challenge` rejoué → 409 | Implémenté et testé |
| Intégrité transactionnelle | `transaction_integrity.py`, `X-Transaction-Signature` | `test_transaction_integrity.py`, montant modifié → 422 | Implémenté et testé |
| TOTP pour les retraits à risque | `totp_service.py`, `/auth/totp/verify` | `test_totp.py`, smoke test 1 000 DH | Implémenté et testé |
| TOTP ≠ remplacement de la biométrie | TOTP exigé seulement après `decision=accepted` | `test_security_flow.py` | Implémenté et testé |
| Limitation : échecs, blocage, signalement | `rate_limiting/limiter.py`, 5/5 min + journal | `test_rate_limiting.py`, événement de blocage | Implémenté et testé (seuil configurable, 5 par défaut) |
| Journal complet, chaîné HMAC, sans données biométriques | `audit_logger.py`, `audit_integrity.py`, `/audit/events` | `test_audit_chain.py`, `/audit/integrity` | Implémenté et testé |
| Scores jamais renvoyés au navigateur | Réponse `/verify` = décision + identifiants | `test_security_flow.py`, `docs/api.md` | Implémenté et testé |
| Deux personnes pour le secours | Jeton superviseur lié à l'opération | `test_security_flow.py`, `test_transaction_integrity.py` | Implémenté et testé |
| Contrat d'API documenté | `docs/openapi.json` (19 chemins, 20 opérations), `docs/api.md` | Généré depuis l'application | Implémenté |
| Démonstration reproductible | `scripts/smoke_test.py` (30 vérifications HTTP), `images/` (100 paires) | Exécution locale documentée | Implémenté |

Les statuts « partiel » et « non réalisé » sont assumés : ils correspondent à
des responsabilités d'autres étudiants ou à des éléments hors périmètre
académique.

## 13. Tests

```bash
python -m pytest -q security/tests backend/app/tests
python scripts/smoke_test.py --pair 1        # serveur lancé, variables chargées
```

- `security/tests/` : **58 tests** unitaires — AES-GCM (AAD, tag, nonce,
  enveloppe), gestion de clés versionnée, Argon2/bcrypt, JWT (expiration,
  `alg:none`, falsification, claims réservés), signature DAB (dérive,
  méthode/chemin, rejeu), nonces, liaison de défi, intégrité de transaction,
  TOTP (vecteurs RFC 6238, rejeu), RBAC, chaîne d'audit (altération,
  suppression, réordonnancement), limitation de débit.
- `backend/app/tests/test_security_flow.py` : **6 tests** de parcours complet
  sans remplacement de dépendances — JWT réel, 401/403, signature DAB et rejeu
  de nonce, retrait à 1 000 DH bloqué sans TOTP puis accepté, montant modifié
  refusé (422), gabarit altéré refusé, secret TOTP chiffré, approbation
  superviseur liée à l'opération.
- `scripts/smoke_test.py` : **30 vérifications** HTTP sur un serveur réel, y
  compris l'idempotence du débit et la validité de la chaîne d'audit.
- Les tests existants de l'étudiant 2 ont été alignés : les anciens 503 sont
  devenus 401/403, et les retraits sont signés comme le ferait un DAB.
- `.github/workflows/ci.yml` exécute désormais `security/tests` avec le reste de
  la suite.

Correspondance avec les noms demandés dans la répartition :

| Fichier demandé | Fichier livré |
|---|---|
| `test_authentication.py` | `test_jwt.py`, `test_password_hashing.py`, `test_atm_auth.py` |
| `test_encryption.py` | `test_encryption.py` |
| `test_anti_replay.py` | `test_anti_replay.py` |
| `test_transaction_security.py` | `test_transaction_integrity.py` |
| `test_rbac.py` | `test_rbac.py` |
| `test_audit.py` | `test_audit_chain.py` |
| — (non demandé) | `test_totp.py`, `test_rate_limiting.py` |

## 14. Risques résiduels et écarts assumés

- **Usurpation de présentation** : aucune preuve de vivacité, détecteur non
  réel ; une photo et un faux doigt peuvent tromper le module de l'étudiant 1.
  Risque majeur, hors périmètre de cette branche, à déclarer en soutenance.
- **Seuils biométriques** : valeurs de démonstration ; la sécurité applicative
  ne compense pas un faux rejet ni un faux accepté.
- **État partagé en mémoire** : nonces DAB et compteurs de limitation vivent
  dans le processus. Un déploiement multi-réplicas doit les déplacer vers Redis
  ou PostgreSQL, sinon un rejeu peut passer d'un réplica à l'autre.
- **Révocation JWT** : `/auth/logout` révoque le `jti` du jeton présenté (table
  `revoked_tokens`) ; le jeton d'approbation superviseur reste réutilisable 120 s pour
  la même opération exacte.
- **Signature de la requête DAB (E3-5)** : limite connue. Ni le corps ni la chaîne
  de requête ne sont couverts par `X-ATM-Signature` (seuls identifiant, horodatage,
  nonce, méthode et chemin le sont) : un corps modifié en transit sur
  `/auth/challenge` n'est pas détecté par cette signature. Le montant reste protégé
  au débit par `X-Transaction-Signature`. La correction (SHA-256 du corps et chaîne
  de requête dans la chaîne canonique) est liée au signeur du DAB, livré en phase 2.
- **TLS/mTLS** : terminé par le proxy ; `scripts/generate_test_certs.sh` ne
  produit que des certificats locaux de démonstration.
- **Secrets** : clés en variables d'environnement, en clair dans la mémoire du
  processus ; pas de HSM/KMS.
- **Audit** : la chaîne détecte une altération, elle n'empêche pas la
  suppression de toute la table ; la copie hors site reste une tâche
  d'exploitation.
- **Purge et droits des personnes** : pas de purge planifiée ni de portail
  d'accès/rectification ; la révocation manuelle couvre l'effacement.
- **Trois tests de `biometrics/tests/test_evaluation.py`** échouent déjà sur
  `main` (`NameError: _thresholds` dans `biometrics/evaluation/metrics.py`) ;
  hors périmètre de cette branche, signalé sans être masqué.

## 15. Handoff à l'étudiant 4

Ce qui est stable et documenté : `docs/api.md`, `docs/openapi.json` (19 chemins, 20 opérations),
les codes d'erreur (format unique `{"detail":{"code","message"}}`), le flux TOTP, et le refus fail-closed sans clés.

Points d'intégration à respecter côté interfaces :

1. **Aucun secret du DAB dans React.** Les en-têtes `X-ATM-*` et
   `X-Transaction-Signature` doivent être produits côté serveur : prévoir un
   petit proxy signeur pour le « DAB simulé » (même logique que
   `scripts/smoke_test.py`) ou un service local dédié. Une clé HMAC dans le
   bundle navigateur annule M2 et M4.
2. **`totp_uri` n'est affiché qu'une fois**, à l'enrôlement ; ne jamais le
   journaliser ni le stocker côté frontend au-delà du QR.
3. **La décision vient du backend** : ne pas recalculer de score ni décider
   côté interface ; `/verify` ne renvoie jamais de score.
4. **Gérer les statuts** : `401` (reconnexion), `403` (rôle ou TOTP requis),
   `409` (défi/nonce/transaction déjà utilisés), `422` (signature ou gabarit
   invalides), `429` (trop de tentatives ; `fallback_required` oriente vers le
   secours), `503` (clés absentes : `security_misconfigured`, sans nom de variable).
5. **Images de démonstration** : `images/faces` et `images/fingerprints`
   (`face_XX` ↔ `finger_XX` pour la même personne) ; jamais de données réelles.
6. **TLS** : le proxy nginx et le `docker-compose.yml` restent à produire côté
   étudiant 4 ; les certificats de test sont générés par
   `scripts/generate_test_certs.sh` et ne sont pas poussés.
