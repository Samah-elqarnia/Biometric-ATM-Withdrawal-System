# Cas d'usage et architecture — étudiant 2

## Contexte et finalité

Prototype académique de retrait **fictif** sans carte. L'agent enregistre un
client et ses deux gabarits après consentement ; le DAB simulé demande une
vérification **1:1** puis un débit fictif, seulement si les deux modalités
et les règles bancaires l'autorisent. La biométrie n'est pas utilisée pour
identifier un client dans une base 1:N. Une alternative non biométrique
existe en agence sous contrôle distinct du superviseur.

## Acteurs / cas d'usage

- **Agent** : enrôlement avec consentement, lecture du profil et demande de
  retrait alternatif avec contrôle de la CNIE.
- **Client** : présentation du visage et de l'empreinte au DAB ; TOTP pour
  montant à risque (à intégrer).
- **DAB** : défi à usage court lié au client, au compte, au montant et au DAB,
  vérification, demande de retrait.
- **Superviseur** : suspension/réactivation, révocation ou remplacement de
  gabarits, approbation distincte du retrait de secours.
- **Auditeur** : lecture des événements autorisés (à intégrer).

## Architecture et flux de données

Deux frontends distincts (à réaliser) → API FastAPI → services SQLAlchemy
→ PostgreSQL. Seul le service biométrique appelle les trois fonctions de
`biometrics.api`; seule l'API retourne la décision, jamais les scores ou les
gabarits. L'identité civile est dans `clients`; un `subject_id` pseudonyme
sépare `biometric_templates` via `subject_links` (accès à restreindre à
l'étape sécurité). Les montants sont en `NUMERIC`, les soldes sont fictifs.
Les images sources sont traitées en mémoire, jamais enregistrées par le
backend.

`enroll` crée client actif, lien, gabarits et compte (solde zéro) dans une
transaction. Le seed peuple les seuls comptes DEMO en test. Un défi a une
durée de vie, 3 essais maximum et un statut ; vérification acceptée crée une
session liée au même compte/montant/DAB. Le retrait verrouille la ligne de
compte sous PostgreSQL, compare toutes les liaisons, vérifie solde/plafond
quotidien, puis effectue débit, transaction unique et consommation du défi
en **une** transaction. Même clé et mêmes paramètres donnent la même
transaction. Suspension ou révocation empêche un nouveau défi. Révocation
vide les octets des gabarits, conserve un état tombstone.

## Protection / limites et prochaines étapes

- **Étudiant 2** : `TemplateCipher` existe, mais `TestOnlyCipher` est
  volontairement non chiffrant et refuse sans opt-in. Aucune donnée réelle
  ne doit être enregistrée tant que l'étudiant 3 ne l'a pas remplacé par
  AES-256-GCM avec nonce unique, clé hors dépôt et version de clé.
- **Étudiant 3** : JWT/RBAC, identité technique DAB, approbation superviseur
  indépendante, TOTP chiffré, audit HMAC, TLS et limitation robuste.
  L'absence de ces composants bloque les routes : **pas de backend public
  opérationnel à ce stade**.
- **Étudiant 1** : les résultats actuels sont synthétiques ; l'évaluation
  et les modèles n'établissent pas une performance biométrique réelle.
- **Validation** : tests API sur SQLite + migration testée sur SQLite.
  SQLite n'implémente pas `FOR UPDATE` ; l'essai de concurrence est écrit
  pour PostgreSQL et s'exécute en CI, mais exige un serveur PostgreSQL local
  pour être vérifié hors CI.
