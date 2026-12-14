# Parcours navigateur (scénario I) : procédure manuelle

**Statut de cette procédure manuelle : non exécutée.** Personne n'a déroulé à la main les tableaux
ci-dessous : leurs colonnes « Résultat » restent « Non exécuté » et aucun résultat n'y est déclaré.

**Parcours automatisés (ajoutés ensuite) :** le dépôt contient un projet Playwright (Chromium
headless), `e2e/`, dont `e2e/tests/parcours.spec.js` définit 8 tests :
S1 connexion agent ; S2 création de client avec consentement obligatoire ; S3 enrôlement visage +
empreinte ; S4 retrait DAB réussi ; S5a biométrie refusée puis orientation vers l'agence ;
S5b secours avec approbation du superviseur ; S6 révocation et suppression par le superviseur ;
S6b un client révoqué ou supprimé ne retire plus au DAB. Ils recouvrent les parcours I1 à I3
ci-dessous, à l'exception du QR TOTP rechargé (I1.3), de l'onglet Réseau (I1.7), du journal d'audit
et des déconnexions (I3.4 et I3.5). Les 17 captures de `docs/captures/` (`e2e_*.png`) proviennent de ces tests.
Le dépôt ne conserve pas de journal d'exécution : la commande de lancement est dans `README.md`
(section « Tests de bout en bout (e2e) »). **Ces tests ne sont pas lancés par la CI.**
Les tests Vitest des deux applications (`frontend/*/tests`) sont des tests de composants, pas des
parcours de bout en bout.

Les trois parcours ci-dessous sont à dérouler à la main sur une pile neuve (voir `README.md`),
en HTTPS avec le certificat de TEST (`deploy/nginx/certs/ca.crt`, à faire approuver par le
navigateur ou à accepter explicitement pour ce site de démonstration). Données fictives.
Pour chaque étape, noter le résultat observé dans la colonne « Résultat » (réussi / échoué) avec
la date et le nom de la personne qui l'a exécuté. Mot de passe des comptes fictifs :
`deploy/gen-env.sh --show-demo-credentials` (comptes `agent1`, `supervisor1`, `auditor1`, `admin1`).
Préparer des images de visage et d'empreinte autorisées pour l'enrôlement, une seconde
capture des mêmes modalités pour la vérification, et des images d'une autre identité pour
le refus. Dans les tableaux ci-dessous, `enr_*`, `ok_*` et `ko_*` désignent ces fichiers
locaux ; le dépôt ne les génère pas. Les seuils ont été calibrés sur des textures
synthétiques : les résultats attendus avec d'autres images restent à vérifier.

## I1. Retrait nominal accepté

| # | Action | Attendu | Résultat |
|---|--------|---------|----------|
| 1 | Ouvrir `https://localhost:8443/agency/`, se connecter en `agent1` | Tableau de bord ; rôle « agent » affiché (identité lue via `/auth/me`) | Non exécuté |
| 2 | Enrôlement : saisir un client fictif, cocher le consentement, fournir `enr_visage.png` et `enr_empreinte.png` | Succès ; fiche client active ; QR TOTP affiché une seule fois | Non exécuté |
| 3 | Noter l'identifiant du client ; recharger la page | Le QR TOTP n'est plus affiché ; aucun secret en `localStorage`/`sessionStorage` (outils de développement) | Non exécuté |
| 4 | Ouvrir `https://localhost:8443/atm/`, identifier le client, choisir un retrait de `500.00` | Défi émis | Non exécuté |
| 5 | Fournir `ok_visage.png` et `ok_empreinte.png` | Acceptation ; aucun score affiché ; pas de saisie TOTP (500 < seuil) | Non exécuté |
| 6 | Valider le retrait | Retrait accepté pour `500.00` ; solde de la fiche (agence) diminué de 500.00 | Non exécuté |
| 7 | Onglet Réseau des outils de développement | Aucun en-tête `X-ATM-*` émis par le navigateur ; requêtes vers `/api/atm/...` seulement | Non exécuté |

## I2. Biométrie refusée

| # | Action | Attendu | Résultat |
|---|--------|---------|----------|
| 1 | Sur un autre client enrôlé, `/atm/`, retrait de `200.00`, fournir `ko_visage.png` et `ko_empreinte.png` | Refus affiché ; aucun score ; solde inchangé | Non exécuté |
| 2 | Recommencer deux fois (3 refus au total) | Au défi suivant : message « Rendez-vous à l'agence », parcours arrêté, session DAB nettoyée, aucun nouvel essai automatique | Non exécuté |
| 3 | Dans `/agency/`, fiche du client | Solde inchangé, aucune transaction | Non exécuté |

## I3. Secours avec approbation du superviseur

| # | Action | Attendu | Résultat |
|---|--------|---------|----------|
| 1 | Sur le client bloqué (I2), `/agency/` en `agent1` : page « Retrait de secours », montant `300.00` | Le portail demande l'approbation d'un superviseur ; aucune case à cocher ne la simule | Non exécuté |
| 2 | Le superviseur (`supervisor1`, autre session) approuve l'opération exacte | Jeton d'approbation transmis ; ses identifiants ne sont pas conservés par l'agent | Non exécuté |
| 3 | L'agent exécute le retrait | Retrait accepté pour `300.00` ; une seule transaction de type « alternative » dans la fiche | Non exécuté |
| 4 | Connexion `auditor1`, page Journal d'audit | Événements `supervisor_approval_issued`, `supervisor_approval_used`, `withdrawal_alternative` et le refus des étapes précédentes présents ; intégrité « valide » | Non exécuté |
| 5 | Déconnexion de chaque session | Retour à la connexion ; le jeton précédent est refusé (401) | Non exécuté |

## Autres parcours du scénario I (hors des trois prioritaires)

Retrait avec TOTP, consultation de l'audit, vérification d'intégrité, expiration de session :
**Non exécuté** côté interface (aucun test Playwright ne les couvre). Côté API, ils sont couverts par les scénarios C, D et H de la suite
automatisée (`tests/integration/`), pas côté interface.
