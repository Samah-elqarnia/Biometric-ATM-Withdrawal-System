# DAB simulé (prototype)

Application React + Vite du distributeur simulé : retrait sans carte par vérification
biométrique (visage + empreinte). Clients, comptes, soldes et retraits sont **fictifs** ; la
biométrie du projet est **synthétique**. Le DAB ne prend aucune décision biométrique ou
bancaire : il affiche ce que renvoie le backend et n'affiche jamais de score.

## Lancer

```bash
npm ci
npm run dev      # http://127.0.0.1:5174 ; /api/atm est relayé vers le signer http://127.0.0.1:8080
npm test         # vitest (jsdom)
npm run build    # sortie dans dist/, base /atm/
```

Même origine que l'API : le DAB appelle `/api/atm/...` (aucun CORS, aucune URL absolue). Le
signer (`deploy/atm-signer`) n'accepte que `POST /auth/challenge`, `/verify`,
`/auth/totp/verify` et `/withdrawals/authorize`, ajoute `X-ATM-*` (et
`X-Transaction-Signature` pour le retrait) puis relaie vers FastAPI. Le proxy Vite retire le
préfixe `/api/atm` ; en production nginx fait de même (Lot 3) et renvoie `index.html` pour
les chemins sous `/atm/`. `base` vaut `/` en développement et `/atm/` au build, comme le
portail agence. Le navigateur n'envoie aucun en-tête `X-ATM-*` et ne détient aucun secret.

Pour essayer en local : backend (voir `backend/README.md`), puis le signer avec `ATM_ID`
(= `SEED_ATM_ID`), `ATM_SECRET` (= `ATM_KEYS[ATM_ID]`) et `ATM_BACKEND_ORIGIN`, puis
`npm run dev`.

## Parcours

Accueil, Commencer, identification (CNIE ou identifiant client : champ `identifier`, saisie
masquée, affichée masquée ensuite), opération (retrait seul), montant (100, 200, 300, 500,
1000 DH ou personnalisé), `POST /auth/challenge`, import des deux images (mode fichiers),
`POST /verify`, TOTP si `totp_required`, **confirmation explicite**, `POST
/withdrawals/authorize`, résultat, retour à l'accueil (tout est effacé). Pas de caméra, pas
de lecteur d'empreintes réel, pas de consultation du solde (aucune route DAB autorisée).

## Machine à états

`home > identify > operation > amount > biometric > (totp) > confirm > result`
(`src/context/sessionMachine.js`, reducer pur). Une action reçue hors de son état d'origine
est ignorée. L'URL ne décide jamais de l'étape : une garde unique (`App.jsx`) redirige
(sans historique) toute URL qui ne correspond pas à l'étape courante, donc l'accès direct ou
le bouton retour après une session terminée ramène à l'accueil sans rien rejouer ni afficher.

## Sécurité et robustesse

- Aucun stockage persistant (ni `localStorage`, `sessionStorage`, cookie, IndexedDB, ni
  URL) : tout est en mémoire. Effacement à l'annulation, au retour accueil, après un
  résultat, à l'inactivité (120 s, avertissement les 30 dernières secondes) et à
  l'expiration du défi (`expires_at`). Une réponse tardive après annulation est ignorée.
- Montant figé à la création du défi ; « Modifier le montant » abandonne défi, session, clé
  d'idempotence et images. Le montant renvoyé par le serveur fait foi. Montants en chaînes
  `NNN.NN`, aucun calcul flottant.
- Idempotence : `atm-<randomUUID>` générée une fois par défi (une tentative de retrait).
  Aucun retry automatique. Après un réseau coupé, un délai dépassé ou un 5xx sur
  `/withdrawals/authorize`, l'écran affiche « Résultat incertain : ne pas réessayer sans
  vérification, voir l'agence » (ni succès ni refus). `409 transaction_already_executed` est
  traité de la même façon (issue non garantie). Seule une action explicite (« Vérifier avec
  la même référence ») renvoie la **même** opération avec la **même** clé : le backend
  répond d'abord par la transaction existante pour cette clé, donc pas de double débit.
  Quitter l'écran oublie la clé. « Aucun retrait n'a été effectué » n'est affiché que pour les
  refus survenant avant tout débit (liste `NO_DEBIT_CODES`).
- **HTTPS ou localhost obligatoire** : `crypto.randomUUID` n'existe qu'en contexte sécurisé.
  Sans lui, le DAB le détecte avant `/auth/challenge` (aucun défi créé) et affiche « Ce poste
  doit être servi en HTTPS ou depuis localhost ».
- « Annuler » est désactivé pendant `/withdrawals/authorize` en vol (le débit peut aboutir et
  l'issue doit rester visible). Il reste actif pendant `/verify` et `/auth/totp/verify` :
  aucune écriture financière, une réponse tardive est ignorée.
- Le compte à rebours du défi (120 s) est affiché aux étapes vérification, TOTP et
  confirmation, et le défi expiré efface tout (sauf pendant un authorize en vol : le serveur
  tranche). Un résultat normal revient seul à l'accueil sans message d'inactivité ; un
  résultat incertain n'est jamais effacé automatiquement.
- Au stade `/auth/challenge`, client inconnu, suspendu ou compte inactif donnent le même texte
  générique (pas de fuite d'existence).
- Anti double soumission : verrou synchrone + bouton désactivé. Annulation à chaque étape.
- Les erreurs sont décidées sur `code` (table dans `src/utils/errors.js`) ; le `message` du
  serveur n'est jamais affiché. 429 `fallback_required` : « Rendez-vous à l'agence », parcours
  arrêté ; autres 429 : délai `Retry-After` affiché, bouton bloqué.
- Aucun identifiant interne (client, compte, défi, session, nonce) à l'écran.

## Limites

- Fichiers d'image : le type MIME vide est toléré si l'extension est valide (jpg, jpeg, jpe, jfif, png, bmp) ; le backend reste juge.
- Le code TOTP est fixé à 6 chiffres (le schéma backend accepte 6 à 8 caractères).
- Le défi dure 120 s côté serveur : serré pour un import de fichiers.
- L'annulation est locale : aucune route DAB ne permet d'abandonner un défi côté serveur
  (il expire seul, 120 s).
- Le signer et le backend ne distinguent pas un délai dépassé d'une indisponibilité par le
  code (`upstream_unavailable`) : les deux sont traités comme incertains.
- Sur `/auth/totp/verify`, le code `authentication_failed` (401) sert à la fois au code faux
  et à l'authentification du DAB : le texte reste prudent.
- La péremption de la session de vérification (180 s) n'est pas connue du poste : c'est le
  serveur qui la signale (`session_used_or_expired`). L'horloge du poste est supposée juste
  pour `expires_at`.
- Aucun test dans un vrai navigateur ; la biométrie est synthétique (pas de conformité
  légale revendiquée).
