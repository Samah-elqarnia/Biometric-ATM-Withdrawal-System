# Tests d'intégration (LOT 5)

Suite `pytest` + `requests` (déjà présents dans `.venv`, aucune nouvelle dépendance) qui s'exécute
contre la **pile Docker Compose réelle** (projet `atmdemo`) : nginx (TLS) -> ATM signer -> backend
FastAPI -> PostgreSQL. Données fictives, biométrie **synthétique** : ces tests valident
l'intégration, pas la précision biométrique, et ne disent rien de la conformité légale.

Les requêtes passent par `https://localhost:8443` avec `--cacert deploy/nginx/certs/ca.crt`
(`verify` pointe sur ce fichier, jamais `False`). PostgreSQL et le backend ne sont atteints que par
`docker compose -p atmdemo exec` (états de base, requêtes DAB forgées dans le conteneur : le
secret du DAB n'en sort pas).

## Lancer

```bash
deploy/gen-env.sh                      # .env de test (ignoré par git, mode 600)
docker compose up -d --build           # attendre que db, backend, atm-signer, nginx soient « healthy »
tests/integration/run.sh               # toute la suite ; rc != 0 au moindre échec
docker compose -p atmdemo down -v      # arrêt et suppression des volumes de la démonstration
rm -f .env
```

Équivalent sans le script : `PYTHONDONTWRITEBYTECODE=1 PYTHONPATH=. .venv/bin/python -m pytest -p no:cacheprovider tests/integration -ra`.
Options pytest utiles : `-k test_b`, `-x`. Le tableau « scénario -> réussi / échoué / non exécuté »
s'affiche à la fin ; les éléments non exécutés y sont détaillés avec leur raison.

Prérequis : Docker Compose, `.venv` du dépôt (numpy, Pillow, PyJWT, requests, pytest), certificats de
test (`deploy/nginx/gen-certs.sh`). Lancer sur une **pile neuve** : les limiteurs du backend sont en
mémoire (5 échecs de connexion par compte, 20 par IP sur 5 minutes) et les tests en consomment quelques-uns.

## Contenu

| Fichier | Scénario |
|---|---|
| `test_a_enrolement.py` | A : enrôlement, client existant, consentement, image invalide, modalité manquante, TOTP, gabarits chiffrés |
| `test_b_biometrie.py` | B : acceptation, refus visage / empreinte / les deux, qualité, échecs répétés (429 `fallback_required`), absence de score |
| `test_c_retraits_totp.py` | C : retraits, TOTP (valide, faux, expiré, rejoué), solde, plafond, suspendu, révoqué, montant modifié, défi expiré / réutilisé, un seul débit |
| `test_d_auth_rbac.py` | D : connexion, limitation, JWT absent / invalide / expiré / révoqué, matrice RBAC |
| `test_e_signature_dab.py` | E : signature valide / invalide / absente, nonce rejoué, horodatage, corps, routes du signer, en-têtes injectés, bundles, contournement de nginx |
| `test_f_cycle_de_vie.py` | F : suspension, réactivation, mise à jour, révocation |
| `test_g_secours.py` | G : secours avec approbation, refus, rôles, solde, plafond, double débit, journalisation |
| `test_h_audit_donnees.py` | H : journalisation, refus malgré rollback, intégrité, altérations contrôlées (journal, gabarit), fuites dans les journaux |
| `test_i_parcours_navigateur.py`, `parcours_navigateur.md` | I : **non exécuté** (aucun outil de pilotage de navigateur) ; procédure manuelle |
| `helpers.py`, `conftest.py`, `backend_probe.py` | client HTTP, fixtures, rapport, sonde exécutée dans le conteneur backend |

## Conventions et limites

- Chaque test crée ses propres clients (CNIE `ITEST-...`, graines de captures déterministes) ; aucun
  test ne dépend de l'ordre, sauf H qui balaie les journaux de toute la session (fichier exécuté en dernier).
- Cadence : la suite reste sous les limiteurs nginx (`atm` 10 requêtes/s, `login` 30/min) pour ne
  tester que les refus de l'application. Elle dure environ une minute.
- Les altérations de H (journal d'audit, gabarit chiffré) sont faites en base de test puis restaurées ;
  la pile est jetable (`down -v`).
- Aucun secret n'est affiché ni écrit : les valeurs sont lues dans `.env` et comparées sans les
  inclure dans les messages d'assertion.
- Non exécutés, avec raison dans le tableau : autorisations concurrentes (C, hors périmètre de ce
  passage), garde de route frontend et redirection après expiration (D, navigateur), suppression de
  client (F, aucune route), parcours navigateur (I).
- Pas d'intégration à la CI dans ce lot : la suite exige Docker Compose et une pile démarrée.
