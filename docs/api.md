# Contrat HTTP — backend simulé (étudiant 2, avant sécurité)

Toutes les routes utilisent la **même** base PostgreSQL ; aucun frontend
n'accède directement aux tables. L'authentification **n'est pas livrée** :
les dépendances de rôle et d'identité DAB refusent par défaut avec HTTP 503.
Les tests utilisent des remplacements de dépendances côté serveur, jamais
des rôles envoyés dans une requête.

| Route | Corps | Réponse | Accès prévu |
|---|---|---|---|
| `POST /enroll` | multipart: `first_name,last_name,cnie,phone,email,consent,face_image,fingerprint_image` | 201 `{status,message,client_id}` | agent |
| `POST /auth/challenge` | `{identifier,amount}` | `{challenge_id,nonce,client_id,account_id,amount,expires_at}` | DAB authentifié (étudiant 3) |
| `POST /verify` | multipart: `client_id,challenge_id,face_image,fingerprint_image` | `{verification_id,decision,totp_required}` | DAB + défi |
| `POST /withdrawals/authorize` | `{session_id,challenge_id,client_id,account_id,amount,idempotency_key}` | `{transaction_id,status,amount}` | DAB + session vérifiée |
| `POST /withdrawals/alternative` | `{client_id,account_id,amount,idempotency_key,cnie_checked}` | `{transaction_id,status,amount}` | agent + approbation distincte superviseur |
| `GET /clients`, `GET /clients/{id}` | — | identité, consentement, statut, dates ; **aucun gabarit** | agent |
| `POST /accounts/{id}/suspend`, `/reactivate` | — | `{status}` | superviseur |
| `PUT /templates/{id}` | multipart: `face_image,fingerprint_image` | `{status:"updated"}` | superviseur |
| `DELETE /templates/{id}` | — | `{status:"revoked"}` ; gabarits effacés | superviseur |
| `GET /metrics` | — | résultats de l'évaluation hors production | admin, test uniquement |

Les routes `POST /auth/login`, `POST /auth/totp/verify` et `GET /audit/events`
sont à intégrer par l'étudiant 3. `/identify` est facultative et non fournie.

Les montants sont décimaux (`NUMERIC(14,2)` en base), exprimés en DH, > 0 et
au plus 2 décimales. CNIE unique, normalisée en majuscules à l'enrôlement.
Images envoyées en fichiers (10 Mo maximum par fichier, PNG/JPEG/BMP
conseillés). Les gabarits ne sont pas renvoyés. Les scores de vérification
restent côté serveur ; `verification_id` est nul si refus. Le seuil TOTP est
configurable ; le retrait qui en a besoin est **refusé 503** jusqu'à l'étudiant
3. La réponse de secours ne devient accessible qu'après une vraie preuve de
supervision (pas de rôle/autorisations autodéclarés).

Codes : `422` champs ou image invalide (erreur biométrique :
`detail: {code, message}`), `409` doublon, plafond, solde, défi rejoué ou
transaction différente avec la même clé ; `403` profil suspendu, rôle sans
permission ou liaison défi/session incorrecte ; `404` profil/compte absent ;
`413` image > 10 Mo ; `503` sécurité indisponible. Les erreurs 401 (JWT absent
ou invalide) sont ajoutées par l'étudiant 3. Ne jamais considérer un 503
comme une autorisation.

## Exemple de séquence (tests HTTP avec identités simulées)

1. L'agent enrôle avec consentement et deux images synthétiques ;
   les images brutes ne sont pas stockées.
2. Le DAB authentifié demande un défi pour le client et le montant.
3. Le DAB envoie les deux images et l'identifiant du défi à `/verify`.
4. Si `decision=accepted` et `totp_required=false`, il transmet **les mêmes**
   client, compte, montant, défi et session à `/withdrawals/authorize`.
5. Rejouer la **même clé et les mêmes paramètres** renvoie l'identifiant de
   la transaction déjà réalisée, sans nouveau débit.

Le verrou PostgreSQL sur le compte protège le solde, le plafond journalier
et l'idempotence contre deux requêtes concurrentes. La démonstration
PostgreSQL est `backend/app/tests/test_postgres_concurrency.py` ; elle exige
un serveur disponible, contrairement aux tests SQLite.
