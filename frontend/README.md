# Interfaces web (prototype)

Deux applications React + Vite, servies par nginx sur la **même origine HTTPS** que l'API
(aucun CORS). Données **fictives**, biométrie **synthétique**, certificats de **test**.
Aucune décision biométrique ou bancaire n'est prise dans le navigateur.

| Application | Dossier | Chemin public | Port Vite (dev) | Appels API | Utilisateur |
|---|---|---|---|---|---|
| Portail agence | `agency-portal/` | `/agency/` | 5173 | `/api/...` vers le backend (JWT en mémoire) | personnel (agent, superviseur, auditeur, admin) |
| DAB simulé | `atm-interface/` | `/atm/` | 5174 | `/api/atm/...` vers l'ATM signer | client à l'écran du DAB |

Détails de chaque application : [agency-portal/README.md](agency-portal/README.md) et
[atm-interface/README.md](atm-interface/README.md).

## Développement avec les proxys Vite

Démarrer le backend (port 8000, voir `backend/README.md`) et, pour le DAB, l'ATM signer (port
8080, voir `deploy/atm-signer/README.md`), puis, dans chaque application :

```bash
cd frontend/agency-portal   # ou frontend/atm-interface
npm ci
npm run dev                 # agence : http://127.0.0.1:5173 ; DAB : http://127.0.0.1:5174
```

Le proxy Vite du portail relaie `/api` vers `http://127.0.0.1:8000` et du DAB `/api/atm` vers
`http://127.0.0.1:8080`, en retirant le préfixe, comme nginx en production.

## Build et tests

```bash
npm test          # vitest (jsdom), dans chaque application
npm run build     # dist/ ; base /agency/ ou /atm/ ; aucun script ni style inline (CSP stricte)
```

## Production locale (nginx, Docker Compose)

L'image `deploy/nginx/Dockerfile` compile les deux applications (`npm ci`, `npm run build`) et
les sert avec nginx. Démarrage, certificats, secrets de test et dépannage : section « Démarrage
avec Docker Compose » du [README racine](../README.md). Configuration, routage et en-têtes de
sécurité : [deploy/nginx/README.md](../deploy/nginx/README.md).

## Parcours de démonstration

1. Portail agence <https://localhost:8443/agency/> : connexion `agent1`, enrôlement d'un client
   fictif (deux images synthétiques ; le QR TOTP n'est affiché qu'une fois).
2. DAB <https://localhost:8443/atm/> : identification du client, montant, import des deux
   images, TOTP si le montant atteint le seuil, confirmation, résultat.
3. Refus : images d'une autre identité ; après 3 refus, « Rendez-vous à l'agence » (429
   `fallback_required`).
4. Secours : l'agent initie un retrait alternatif ; `supervisor1` saisit ses identifiants dans la
   fenêtre d'approbation ; l'agent exécute avec le jeton d'approbation.
5. Auditeur (`auditor1`) : journal d'audit et vérification d'intégrité ; administrateur
   (`admin1`) : métriques synthétiques (`ENABLE_EVALUATION_METRICS=1` requis).

Les identifiants du personnel sont les comptes fictifs du seed ; le mot de passe de test est la
valeur de `SEED_STAFF_PASSWORD` dans `.env` (généré par `deploy/gen-env.sh`).
