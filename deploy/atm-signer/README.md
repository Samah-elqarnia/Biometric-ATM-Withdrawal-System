# ATM signer

Service interne du DAB simulé. Il relaie exclusivement les quatre requêtes `POST`
vers le backend fixe, en transmettant le corps brut, y compris les délimitations
multipart. Il produit les en-têtes `X-ATM-*` et, pour le retrait, la signature
`X-Transaction-Signature`. Les en-têtes d'authentification envoyés par le
navigateur ne sont jamais relayés.

## Configuration

Variables obligatoires :

- `ATM_ID` : identifiant du DAB actif, égal à `SEED_ATM_ID` côté backend ;
- `ATM_SECRET` : secret HMAC d'au moins 32 caractères, égal à `ATM_KEYS[ATM_ID]`
  côté backend ;
- `ATM_BACKEND_ORIGIN` : origine HTTP(S) interne fixe, par exemple
  `https://backend:8000`, sans chemin, paramètres ni identifiants.

TLS interne (R-101), facultatif hors Compose, fourni par `docker-compose.yml` :

- `ATM_BACKEND_CA_FILE` : AC interne qui approuve le certificat du backend (origine `https`
  uniquement) et, en mTLS, le certificat client de nginx ; le certificat (chaîne et nom) est
  toujours vérifié, TLS 1.2 minimum ;
- `ATM_SIGNER_TLS_CERT` et `ATM_SIGNER_TLS_KEY` (ensemble) : le signer sert alors en HTTPS
  vers nginx (SAN `atm-signer`) et **exige** un certificat client signé par l'AC interne
  (`requestCert` + `rejectUnauthorized`) ; sans eux il sert en HTTP (tests unitaires,
  développement local) ;
- `ATM_CLIENT_CERT_FILE` et `ATM_CLIENT_KEY_FILE` (ensemble) : certificat client présenté au
  backend ; obligatoire quand `ATM_BACKEND_ORIGIN` est en `https` (le backend l'exige).

`ATM_SIGNER_HOST` vaut `0.0.0.0` et `ATM_SIGNER_PORT` vaut `8080` par défaut.
Le service refuse le démarrage sans la configuration obligatoire. La limite de
corps est de 22 Mio, pour deux images de 10 Mio et le multipart ; le délai
backend est de 10 secondes. Aucune redirection backend n'est suivie.

```bash
cd deploy/atm-signer
npm test
ATM_ID='identifiant-du-dab' ATM_SECRET='secret-local-de-32-caracteres-minimum' \
  ATM_BACKEND_ORIGIN='http://127.0.0.1:8000' npm start
```

Ne publiez pas le port du conteneur sur l'hôte. Dans Docker Compose, seul nginx
doit joindre le signer sur un réseau interne ; nginx retire le préfixe public
avant de lui transmettre la requête. Le chemin reçu et signé par le signer doit
être exactement celui vu par FastAPI, sans `/api/`.

Le secret reste côté serveur, hors dépôt et hors bundle React. Ce logiciel ne
prouve pas l'identité matérielle d'un DAB : un navigateur ou terminal compromis
qui atteint l'interface publique peut demander des signatures pour les quatre
routes. Le backend impose toujours les défis, les rôles, les contrôles
biométriques et la signature de transaction.

E3-5 : la signature `X-ATM-Signature` couvre l'identifiant du DAB, l'horodatage,
le nonce, la méthode, la cible de la requête (`chemin`, ou `chemin?chaîne` quand
une query est présente) et le SHA-256 hexadécimal des octets bruts du corps. Le
signer calcule l'empreinte sur le tampon exact qu'il transmet au backend, et
signe la cible exacte qu'il relaie : une chaîne de requête ajoutée ou modifiée
après signature est refusée (401). Toute évolution de la chaîne canonique doit
être coordonnée avec `security/authentication/atm_auth.py` et ses tests ; le
vecteur de test commun est dans `security/README.md`.
