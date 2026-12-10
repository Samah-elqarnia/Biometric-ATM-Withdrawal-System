# Portail agence (prototype)

Application React + Vite pour le personnel de l'agence. Clients, comptes, soldes et
retraits sont **fictifs** ; la biométrie du projet est **synthétique**. Ce portail ne prend
aucune décision biométrique ou bancaire : il affiche ce que renvoie l'API.

## Lancer

```bash
npm install
npm run dev      # http://127.0.0.1:5173 ; /api est relayé vers http://127.0.0.1:8000
npm test         # vitest (jsdom)
npm run build    # sortie dans dist/, base /agency/
```

Même origine que l'API : le portail appelle `/api/...` (aucun CORS, aucune URL absolue). En
développement, le proxy Vite retire le préfixe `/api` ; en production, nginx fait de même
et doit renvoyer `index.html` pour les chemins sous `/agency/` (Lot 4).

## Session

Le JWT reste dans une variable de module (`src/services/api.js`), jamais dans un stockage du
navigateur, un cookie ou l'URL. Pas de refresh token : recharger la page demande une nouvelle
connexion. Identité et rôle viennent de `GET /auth/me` ; un minuteur sur `expires_at`
déconnecte localement ; 401 renvoie à la connexion ; `POST /auth/logout` révoque le jeton
(si la révocation échoue, le portail le dit).

## Rôles (miroir de `security/authorization/roles.py`, le backend décide)

| Rôle | Écrans |
|---|---|
| agent | tableau de bord, clients, enrôlement, retrait de secours |
| supervisor | clients, enrôlement, suspension/réactivation, gabarits (mise à jour/révocation) |
| auditor | journal d'audit et intégrité (lecture seule) |
| admin | métriques d'évaluation (synthétiques) |

## Retrait de secours : conception

1. L'agent choisit le client, confirme la CNIE, saisit le montant (chaîne `500.00`) et un motif.
2. Une fenêtre d'approbation sépare l'identification du superviseur : il saisit **ses**
   identifiants ; `POST /auth/login` (appel isolé, sans la session de l'agent) puis
   `POST /auth/approval` avec **son** JWT, pour l'opération exacte (client, compte, montant,
   clé d'idempotence, CNIE vérifiée). Champs et JWT du superviseur sont effacés ; son JWT est
   révoqué au mieux. Seul le jeton d'approbation (durée courte) reste en mémoire.
3. L'agent exécute `POST /withdrawals/alternative` avec `X-Supervisor-Approval`.

Le superviseur est présent sur le poste de l'agent : l'API n'offre pas de file d'approbations
à distance. Le champ « motif » reste local : l'API n'a pas de champ correspondant.

## Limites

- Le sélecteur de client du retrait de secours ne charge que les 200 premiers clients (maximum de `GET /clients?limit=`) ; un client au-delà n'est accessible qu'en ouvrant sa fiche puis « Retrait de secours ».
- La case « J'ai vérifié la CNIE » de l'enrôlement est un garde-fou d'interface : elle n'est pas transmise à `POST /enroll` (l'API n'a pas de champ correspondant). Dans le secours, en revanche, `cnie_checked` est transmis et lié à l'approbation.
- Si la réponse de `/enroll` est perdue (coupure réseau après un enrôlement réussi), le QR TOTP n'a jamais été affiché et ne peut plus l'être : un nouvel essai donne 409 (`cnie_already_enrolled`).
- La validation d'image côté navigateur repose sur le type MIME et l'extension déclarés ; le contenu réel est vérifié par le backend seulement.
- Un 401 à l'exécution du secours est traité comme une approbation expirée (l'agent n'est pas déconnecté) ; le JWT de l'agent est alors contrôlé par `GET /auth/me`, dont un 401 le déconnecte. Un 403 à cette étape est lu comme « approbation liée à une autre opération » (l'API utilise le même code `authorization_failed` pour un refus de permission).
- Le brouillon d'enrôlement (identité saisie, jamais les images) est effacé à la sortie des écrans d'enrôlement et à la déconnexion.

- QR TOTP généré localement (`qrcode`), affiché une fois puis oublié.
- La CNIE est renvoyée en clair par l'API ; le portail n'en affiche que les 3 derniers caractères.
- Les écrans sont testés par des tests unitaires et d'intégration jsdom, pas par un navigateur réel.
