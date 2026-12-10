# Handoff vers étudiant 3 — sécurité / confiance numérique

> **État actuel (fin de phase 2)** : ce document décrit l'état du backend **avant**
> `v0.3-securite`. Les remplacements listés ci-dessous ont été faits : `TestOnlyCipher`
> a été supprimé au profit d'un chiffrement AES-256-GCM, le personnel s'authentifie par
> JWT avec RBAC, le DAB par signature HMAC (via le signer `deploy/atm-signer/`), et
> `/auth/login`, `/auth/totp/verify` et `/audit/events` existent. Le mTLS n'est pas
> implémenté. Pour l'état courant, voir `security/README.md` et `AUDIT.md`.

## Ce qui peut être réutilisé

- **Contrat biométrique** : `biometrics.api` expose les trois fonctions du
  contrat. Le backend importe exclusivement cette API depuis
  `backend/app/services/biometric_service.py`. Les scores ne quittent pas le
  service backend (`/verify` renvoie décision, ID de session, indicateur TOTP).
  Formats JPEG/PNG/BMP, 10 Mio maximum, version de gabarit contrôlée.
- **Schéma** : `clients` → `subject_links` → `biometric_templates` séparent
  identité civile et gabarit ; colonnes de nonces optionnelles et
  `key_version` en place. `auth_challenges`, `auth_sessions`, `atm_devices`,
  `users`, `totp_secrets`, `audit_events` existent dans la migration initiale.
- **Retrait** : verrou de ligne PostgreSQL du compte, idempotence en base et
  liaison client/compte/montant/DAB/session/défi ;
  `backend/app/services/withdrawal_service.py`. Procédure alternative
  commune aux limites bancaires dans `fallback_service.py`.
- **Tests** : `python -m pytest -q biometrics/tests backend/app/tests` (SQLite
  pour API, essai concurrence sous PostgreSQL si `TEST_DATABASE_URL`).
  `docs/api.md` décrit routes et codes.

## Remplacements requis AVANT un serveur utilisable

1. `backend/app/services/template_cipher.py` : remplacer
   `TestOnlyCipher` (octets en clair, opt-in test) par un `TemplateCipher`
   AES-256-GCM ; nonce aléatoire indépendant par modalité/chiffrement,
   contrôle de tag, clé hors Git/base, version de clé. Migrer les données
   synthétiques provisoires en les supprimant ; ne jamais « migrer » de
   données réelles non protégées.
2. `backend/app/security_boundary.py` : substituer à `get_actor`,
   `get_atm`, `get_supervisor_approval` une authentification serveur
   JWT/RBAC, mTLS ou signature DAB, et une preuve distincte de supervision
   attachée à **la même opération**. Aucune identité DAB/clé dans React.
   Les endpoints répondent actuellement 503 par défaut ; ne pas remplacer
   par des identités autodéclarées dans des en-têtes.
3. Ajouter `/auth/login`, `/auth/totp/verify`, `/audit/events` ; générer le
   secret TOTP sous forme protégée à l'enrôlement et remettre son QR **une
   fois**. Le TOTP ne doit jamais compenser une biométrie rejetée. Le
   retrait à risque renvoie actuellement 503 au lieu de débiter.
4. Authentifier le DAB **avant** d'émettre un défi, contrôler nonce/durée/
   usage unique et session. Ajouter temporisation/blocage après trois
   échecs, journal HMAC couvrant aussi création, connexion, suspension,
   révocation. Les événements actuels sont incomplets et non chaînés.
5. TLS/HTTPS, contrôle des accès aux liens pseudonymes, tests 401/403,
   rejet de relecture, d'altération de gabarit chiffré et de montant.

## Limites biométriques à déclarer, non à dissimuler

Les courbes `biometrics/evaluation/results/` sont uniquement tirées de
**textures synthétiques**, 40 identités fictives et 40+/300− essais dans
chacun des splits validation/test. Les 0 erreurs observées ne sont pas des
performances humaines. `face/detection.py` n'est pas un détecteur réel ;
pas de contrôle de vivacité, de modèle ArcFace/FaceNet ni de jeu humain
consenti. Aucun sujet humain ne doit être enrôlé sur ce module avant
remplacement et validation. Les seuils `biometrics/config.py` sont
**calibrés uniquement pour la démonstration**.

Le tag local `v0.1-biometrie` pointe vers une version *antérieure* aux
corrections ; ne pas le présenter comme état final sans validation par le
groupe. Aucun push ou PR n'a été effectué depuis la session.
