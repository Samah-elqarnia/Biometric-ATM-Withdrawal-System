#!/usr/bin/env bash
# Verification REELLE du routage nginx (Lot 3). Voir README.md, section "Verification".
#
# Prerequis (non demarres par ce script) :
#   - image `lot3-nginx` construite :  docker build -f deploy/nginx/Dockerfile -t lot3-nginx .
#   - certificats : deploy/nginx/gen-certs.sh (appelle aussi deploy/gen-internal-certs.sh : TLS interne)
#   - backend FastAPI en HTTP clair sur l'hote :8000 et ATM signer en HTTP clair sur l'hote :8080 ;
#     base jetable seedee (agent1) et DEMO_INITIAL_BALANCE=5000.00.
#     nginx joint ses amonts en HTTPS VERIFIE (AC interne, SAN backend / atm-signer) : le script
#     place devant ces deux ports un relais TLS jetable (conteneur lot3-tlsfront, alias reseau
#     "backend" et "atm-signer", certificats de deploy/internal-certs, relais TCP vers l'hote via
#     host-gateway). nginx n'est pas modifie pour le test (aucune verification desactivee).
# Variables obligatoires : STAFF_PASSWORD, FACE_ENR, FP_ENR, FACE_VER, FP_VER (PNG)
# Optionnelles : BAD_FACE, BAD_FP (autre identite : essai du 429 fallback_required),
#                HOST_GATEWAY (defaut host-gateway), KEEP=1 (ne pas supprimer les conteneurs lot3-*).
#                INTERNAL_CERTS (defaut deploy/internal-certs).
# Le script cree et supprime UNIQUEMENT : conteneurs lot3-nginx, lot3-echo, lot3-tlsfront, lot3-nginx-echo,
# lot3-nginx-host et reseaux lot3-net et lot3-net-real. Ports hote : 8081 (HTTP), 8443 (HTTPS), 9080/9443 (nginx + stub d'echo), 9081 (nginx avec PUBLIC_HOST).
set -uo pipefail

HERE="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
ROOT="$(cd "$HERE/../.." && pwd)"
CA="${CA:-$HERE/certs/ca.crt}"
IMAGE="${IMAGE:-lot3-nginx}"
HTTP_PORT=8081; HTTPS_PORT=8443; MTLS_PORT=9444; EHTTPS=9443; EHTTP=9080
BASE="https://localhost:$HTTPS_PORT"; EBASE="https://localhost:$EHTTPS"
PYTHON="${PYTHON:-python3}"
export PYTHONDONTWRITEBYTECODE=1
TMP="$(mktemp -d)"
pass=0; failn=0; skipn=0

ok()   { pass=$((pass+1)); printf '[ok]   %s\n' "$1"; }
bad()  { failn=$((failn+1)); printf '[FAIL] %s\n' "$1"; }
skip() { skipn=$((skipn+1)); printf '[skip] %s\n' "$1"; }
eq()   { if [ "$2" = "$3" ]; then ok "$1 (= $3)"; else bad "$1 (attendu '$2', obtenu '$3')"; fi; }
has()  { if grep -aqiE -- "$2" "$3"; then ok "$1"; else bad "$1 (motif '$2' absent)"; fi; }
hasnt(){ if grep -aqiE -- "$2" "$3"; then bad "$1 (motif '$2' present)"; else ok "$1"; fi; }

# c : curl vers l'origine publique, certificat verifie (jamais -k). Entetes -> $TMP/h, corps -> $TMP/b.
c()  { curl -sS --cacert "$CA" --max-time 60 -D "$TMP/h" -o "$TMP/b" -w '%{http_code}' "$@"; }
jget() { "$PYTHON" -I -c 'import json,sys;d=json.load(open(sys.argv[1]));print(eval(sys.argv[2]))' "$1" "$2"; }
hcount() { grep -ci "^$1:" "$TMP/h" || true; }

cleanup() {
  if [ "${KEEP:-0}" != 1 ]; then
    docker rm -f lot3-nginx lot3-echo lot3-tlsfront lot3-nginx-echo lot3-nginx-host >/dev/null 2>&1
    docker network rm lot3-net lot3-net-real >/dev/null 2>&1
  fi
  rm -rf "$TMP"
}
trap cleanup EXIT

for v in STAFF_PASSWORD FACE_ENR FP_ENR FACE_VER FP_VER; do
  [ -n "${!v:-}" ] || { echo "variable $v requise" >&2; exit 2; }
done
GW="${HOST_GATEWAY:-host-gateway}"
CERTS="$(dirname "$CA")"
MTLS_DIR="${MTLS_DIR:-$HERE/certs-client}"
IC="${INTERNAL_CERTS:-$ROOT/deploy/internal-certs}"
[ -r "$IC/ca.crt" ] && [ -r "$IC/backend/server.key" ] && [ -r "$IC/atm-signer/server.key" ] || { echo "certificats internes absents : lancer deploy/gen-internal-certs.sh" >&2; exit 2; }
ICA=(-v "$IC/ca.crt:/etc/nginx/internal-ca.crt:ro")
ICC=(-v "$IC/nginx:/etc/nginx/internal-client:ro")   # mTLS interne : certificat client de nginx
MBASE="https://localhost:$MTLS_PORT"
[ -r "$CERTS/client-ca.crt" ] && [ -r "$MTLS_DIR/client.crt" ] || { echo "certificats mTLS absents : lancer deploy/nginx/gen-certs.sh (ou gen-mtls-certs.sh)" >&2; exit 2; }

# --------------------------------------------------------------------------- demarrage
docker rm -f lot3-nginx lot3-echo lot3-tlsfront lot3-nginx-echo lot3-nginx-host >/dev/null 2>&1
docker network rm lot3-net lot3-net-real >/dev/null 2>&1
docker network create lot3-net >/dev/null || exit 2
docker network create lot3-net-real >/dev/null || exit 2   # relais TLS + nginx vers le vrai backend (alias distincts de lot3-net : pas de DNS partage avec le stub)
# Relais TLS vers le backend et le signer de l'hote (plain HTTP) : TLS serveur avec les certificats
# internes de test (backend:8000 -> hote:8000, atm-signer:8080 -> hote:8080).
cat > "$TMP/tlsfront.js" <<'JS'
const tls = require('tls'), net = require('net'), fs = require('fs');
for (const [name, port] of [['backend', 8000], ['atm-signer', 8080]]) {
  tls.createServer({ cert: fs.readFileSync(`/pki/${name}/server.crt`), key: fs.readFileSync(`/pki/${name}/server.key`),
    minVersion: 'TLSv1.2' }, (c) => {
    const u = net.connect(port, 'hostgw');
    c.pipe(u).pipe(c);
    const end = () => { c.destroy(); u.destroy(); };
    c.on('error', end); u.on('error', end); c.on('close', end); u.on('close', end);
  }).listen(port, '0.0.0.0');
}
JS
docker run -d --name lot3-tlsfront --network lot3-net-real --network-alias backend --network-alias atm-signer \
  --add-host "hostgw:$GW" -v "$TMP/tlsfront.js:/tlsfront.js:ro" -v "$IC:/pki:ro" node:22-alpine node /tlsfront.js >/dev/null || exit 2
docker run -d --name lot3-nginx --network lot3-net-real \
  -e PUBLIC_HTTPS_PORT=$HTTPS_PORT -v "$CERTS:/etc/nginx/certs:ro" "${ICA[@]}" "${ICC[@]}" \
  -p $HTTP_PORT:80 -p $HTTPS_PORT:443 -p $MTLS_PORT:8443 "$IMAGE" >/dev/null || exit 2

cat > "$TMP/echo.js" <<'JS'
const https = require('https'), crypto = require('crypto'), fs = require('fs');
const handler = (req, res) => {
  const chunks = [];
  req.on('data', (d) => chunks.push(d));
  req.on('end', () => {
    const body = Buffer.concat(chunks);
    const status = Number(req.headers['x-echo-status'] || 200);
    const headers = { 'content-type': 'application/json', 'cache-control': 'public, max-age=60',
      pragma: 'x-echo-pragma', 'x-powered-by': 'echo' };
    if (status === 429) headers['retry-after'] = '7';
    if (status === 401) headers['www-authenticate'] = 'Bearer';
    res.writeHead(status, headers);
    res.end(JSON.stringify({ method: req.method, url: req.url, rawHeaders: req.rawHeaders,
      bodyLen: body.length, bodySha256: crypto.createHash('sha256').update(body).digest('hex'),
      detail: { code: 'echo_error', message: 'echo' } }));
  });
};
// HTTPS avec les certificats internes de test : backend:8000 et atm-signer:8080 (SAN distincts).
for (const [name, port] of [['backend', 8000], ['atm-signer', 8080]]) {
  https.createServer({ cert: fs.readFileSync(`/pki/${name}/server.crt`), key: fs.readFileSync(`/pki/${name}/server.key`) },
    handler).listen(port, '0.0.0.0');
}
JS
docker run -d --name lot3-echo --network lot3-net --network-alias backend --network-alias atm-signer \
  -v "$TMP/echo.js:/echo.js:ro" -v "$IC:/pki:ro" node:22-alpine node /echo.js >/dev/null || exit 2
docker run -d --name lot3-nginx-echo --network lot3-net -e PUBLIC_HTTPS_PORT=$EHTTPS \
  -v "$CERTS:/etc/nginx/certs:ro" "${ICA[@]}" "${ICC[@]}" -p $EHTTP:80 -p $EHTTPS:443 "$IMAGE" >/dev/null || exit 2
docker run -d --name lot3-nginx-host --network lot3-net -e PUBLIC_HTTPS_PORT=$HTTPS_PORT -e PUBLIC_HOST=example.test \
  -v "$CERTS:/etc/nginx/certs:ro" "${ICA[@]}" "${ICC[@]}" -p 9081:80 "$IMAGE" >/dev/null || exit 2
for i in $(seq 1 30); do
  [ "$(curl -s --cacert "$CA" -o /dev/null -w '%{http_code}' "$BASE/healthz")" = 200 ] &&
  [ "$(curl -s --cacert "$CA" -o /dev/null -w '%{http_code}' "$EBASE/healthz")" = 200 ] && break
  sleep 0.5
done

echo "== 1. nginx -t"
out="$(docker exec lot3-nginx nginx -t 2>&1)"; rc=$?
echo "$out"; eq "nginx -t (code retour)" 0 "$rc"

echo "== 2. HTTPS / HTTP / TLS"
eq "GET /agency/ (CA verifiee)" 200 "$(c "$BASE/agency/")"
eq "GET /atm/ (CA verifiee)" 200 "$(c "$BASE/atm/")"
curl -sS -o /dev/null "$BASE/agency/" 2>"$TMP/e"; rc=$?
eq "sans --cacert : echec de verification (curl 60)" 60 "$rc"
r="$(curl -s -o /dev/null -w '%{http_code} %{redirect_url}' "http://localhost:$HTTP_PORT/agency/clients?a=1")"
eq "HTTP -> 301 vers HTTPS sur le port public" "301 https://localhost:$HTTPS_PORT/agency/clients?a=1" "$r"
r="$(curl -s -o /dev/null -w '%{http_code}' --cacert "$CA" -L --max-redirs 1 "http://localhost:$HTTP_PORT/agency/")"
eq "suivre la redirection HTTP aboutit (200)" 200 "$r"
eq "GET / -> 302" "302 /agency/" "$(c "$BASE/" | tr '\n' ' ' | sed 's/ $//') $(grep -i '^location:' "$TMP/h" | awk '{print $2}' | tr -d '\r')"
eq "GET /agency -> 301 relatif" "301 /agency/" "$(c "$BASE/agency") $(grep -i '^location:' "$TMP/h" | awk '{print $2}' | tr -d '\r')"
sc="$(openssl s_client -connect localhost:$HTTPS_PORT -servername localhost -CAfile "$CA" -verify_return_error </dev/null 2>&1)"
echo "$sc" | grep -E "Protocol|Cipher is|Verification|Verify return" | head -5
echo "$sc" > "$TMP/sc"; has "s_client : verification du certificat" "Verification: OK|Verify return code: 0" "$TMP/sc"
has "s_client : TLSv1.3 par defaut" "TLSv1.3" "$TMP/sc"
openssl s_client -connect localhost:$HTTPS_PORT -servername localhost </dev/null 2>/dev/null | openssl x509 -noout -ext subjectAltName > "$TMP/san"
cat "$TMP/san"; has "SAN localhost" "DNS:localhost" "$TMP/san"; has "SAN 127.0.0.1" "127.0.0.1" "$TMP/san"
openssl s_client -connect localhost:$HTTPS_PORT -servername localhost -tls1_2 </dev/null >"$TMP/t12" 2>&1; rc=$?
eq "TLS 1.2 accepte" 0 "$rc"
openssl s_client -connect localhost:$HTTPS_PORT -servername localhost -tls1_1 </dev/null >"$TMP/t11" 2>&1; rc=$?
if [ "$rc" -ne 0 ]; then ok "TLS 1.1 refuse (code $rc)"; else bad "TLS 1.1 accepte"; fi

echo "== 3. Routes React et fichiers statiques"
for p in /agency/clients /agency/audit /atm/resultat; do
  code="$(c "$BASE$p")"; eq "GET $p" 200 "$code"
  has "  $p sert index.html (div#root)" 'id="root"' "$TMP/b"
done
eq "asset inexistant /agency/assets/x.js" 404 "$(c "$BASE/agency/assets/x.js")"
hasnt "  un 404 d'asset n'a pas de Cache-Control immutable" "^cache-control:.*immutable" "$TMP/h"
hasnt "  un 404 d'asset n'a pas de max-age=31536000" "max-age=31536000" "$TMP/h"
hasnt "  corps 404 n'est pas index.html" 'id="root"' "$TMP/b"
eq "asset inexistant /atm/assets/x.css" 404 "$(c "$BASE/atm/assets/x.css")"
eq "fichier inexistant /agency/nope.png (pas de repli)" 404 "$(c "$BASE/agency/nope.png")"
eq "dotfile /agency/.env" 404 "$(c "$BASE/agency/.env")"
for app in agency atm; do
  c "$BASE/$app/" >/dev/null; cp "$TMP/b" "$TMP/idx_$app"
  docker exec lot3-nginx cat "/usr/share/nginx/html/$app/index.html" > "$TMP/disk_$app"
  if cmp -s "$TMP/idx_$app" "$TMP/disk_$app"; then ok "index.html servi = fichier du build ($app)"; else bad "index.html servi != build ($app)"; fi
  js="$(grep -o "/$app/assets/[^\"]*\.js" "$TMP/idx_$app" | head -1)"
  eq "asset $js (hash du build)" 200 "$(c "$BASE$js")"
  has "  Cache-Control immutable" "cache-control: public, max-age=31536000, immutable" "$TMP/h"
  has "  Content-Type JavaScript" "content-type: (text|application)/javascript" "$TMP/h"
  docker exec lot3-nginx test -f "/usr/share/nginx/html$js" && ok "  le fichier existe dans l'image" || bad "  fichier absent de l'image"
  c "$BASE/$app/index.html" >/dev/null; has "  index.html : Cache-Control no-cache" "cache-control: no-cache" "$TMP/h"
done
# La CSP est-elle compatible ? Aucun script ni style inline dans les index.html, aucun style="".
for app in agency atm; do
  if grep -qiE '<style|[^a-z-]style=|onclick=' "$TMP/idx_$app"; then bad "index.html $app contient du code inline"; else ok "index.html $app : ni <style>, ni style=, ni handler inline"; fi
  n="$(grep -ciE '<script' "$TMP/idx_$app")"; m="$(grep -ciE '<script[^>]* src=' "$TMP/idx_$app")"
  eq "  $app : tous les <script> ont src" "$n" "$m"
done

echo "== 4. API du personnel (backend reel)"
code="$(c -X POST -H 'Content-Type: application/json' -d "{\"username\":\"agent1\",\"password\":\"$STAFF_PASSWORD\"}" "$BASE/api/auth/login")"
eq "POST /api/auth/login" 200 "$code"
TOKEN="$(jget "$TMP/b" "d['access_token']")"
eq "GET /api/auth/me avec Bearer" 200 "$(c -H "Authorization: Bearer $TOKEN" "$BASE/api/auth/me")"
eq "  role" agent "$(jget "$TMP/b" "d['role']")"
eq "GET /api/auth/me sans jeton" 401 "$(c "$BASE/api/auth/me")"
has "  WWW-Authenticate relaye" "^www-authenticate:" "$TMP/h"
eq "  code JSON preserve" authentication_failed "$(jget "$TMP/b" "d['detail']['code']")"
eq "login avec mauvais mot de passe" 401 "$(c -X POST -H 'Content-Type: application/json' -d '{"username":"agent1","password":"mauvais-mot-de-passe"}' "$BASE/api/auth/login")"
eq "  code JSON preserve" authentication_failed "$(jget "$TMP/b" "d['detail']['code']")"
eq "GET /api/clients (agent)" 200 "$(c -H "Authorization: Bearer $TOKEN" "$BASE/api/clients?limit=5&q=QS_SENTINEL_9f3a")"
eq "GET /api/audit/events (agent : 403 du backend preserve)" 403 "$(c -H "Authorization: Bearer $TOKEN" "$BASE/api/audit/events?limit=1")"
eq "  code JSON preserve" authorization_failed "$(jget "$TMP/b" "d['detail']['code']")"
eq "POST /api/enroll sans jeton" 401 "$(c -X POST "$BASE/api/enroll")"
CNIE="LOT3-$RANDOM$RANDOM"
enroll() {
  c -X POST -H "Authorization: Bearer $TOKEN" --form-string first_name=Demo --form-string last_name=Lot3 \
    --form-string "cnie=$1" --form-string phone=000000000 --form-string email=fake@example.test \
    --form-string consent=true -F "face_image=@$2;type=image/png" -F "fingerprint_image=@$3;type=image/png" "$BASE/api/enroll"
}
eq "POST /api/enroll multipart (2 images)" 201 "$(enroll "$CNIE" "$FACE_ENR" "$FP_ENR")"
CLIENT_ID="$(jget "$TMP/b" "d['client_id']")"; TOTP_URI="$(jget "$TMP/b" "d['totp_uri']")"
eq "  client_id et totp_uri presents" yes "$([ -n "$CLIENT_ID" ] && [ "${TOTP_URI#otpauth://}" != "$TOTP_URI" ] && echo yes || echo no)"
TOTP_SECRET="$("$PYTHON" -I -c 'import sys,urllib.parse as u;print(u.parse_qs(u.urlparse(sys.argv[1]).query)["secret"][0])' "$TOTP_URI")"
eq "GET /api/clients/{id}" 200 "$(c -H "Authorization: Bearer $TOKEN" "$BASE/api/clients/$CLIENT_ID")"
eq "GET /api/clients/{id}/transactions" 200 "$(c -H "Authorization: Bearer $TOKEN" "$BASE/api/clients/$CLIENT_ID/transactions?limit=5")"
eq "POST /api/auth/logout puis jeton revoque" 200 "$(c -X POST -H "Authorization: Bearer $TOKEN" "$BASE/api/auth/logout")"
eq "  /api/auth/me avec le jeton revoque" 401 "$(c -H "Authorization: Bearer $TOKEN" "$BASE/api/auth/me")"
# Chaque route du personnel, SANS jeton : le backend repond lui-meme 401 authentication_failed.
# Un 403/404 de nginx (codes forbidden/not_found), un 502/504 ou tout autre code feraient echouer.
TOKEN2="$TOKEN"
for spec in "POST /api/auth/logout" "GET /api/auth/me" "POST /api/auth/approval" "POST /api/enroll" "GET /api/clients" "GET /api/clients/abc" \
            "GET /api/clients/abc/transactions" "POST /api/accounts/abc/suspend" "POST /api/accounts/abc/reactivate" \
            "PUT /api/templates/abc" "DELETE /api/templates/abc" "DELETE /api/clients/abc" "POST /api/withdrawals/alternative" \
            "GET /api/audit/events" "GET /api/audit/integrity" "GET /api/metrics" "GET /api/metrics/real" "GET /api/admin/status"; do
  set -- $spec
  code="$(c -X "$1" -H 'Content-Type: application/json' -d '{}' "$BASE$2")"
  if [ "$code" = 401 ] && [ "$(jget "$TMP/b" "d['detail']['code']" 2>/dev/null)" = authentication_failed ] && grep -aqi '^www-authenticate:' "$TMP/h"; then
    ok "$spec atteint le backend (401 authentication_failed + WWW-Authenticate du backend)"
  else bad "$spec : attendu 401 authentication_failed du backend, obtenu $code $(head -c 120 "$TMP/b")"; fi
done
# S-039 : /api/identify est relayee au backend pour le personnel (jamais cote DAB). Le backend la
# desactive par defaut (ENABLE_IDENTIFICATION=0 -> 404 not_found ; active -> 401 sans jeton).
code="$(c -X POST -H 'Content-Type: application/json' -d '{}' "$BASE/api/identify")"
if [ "$code" = 404 ] || [ "$code" = 401 ]; then ok "POST /api/identify atteint le backend ($code : desactivee ou 401 sans jeton)"
else bad "POST /api/identify : attendu 404 (desactivee) ou 401 (activee), obtenu $code"; fi
eq "POST /api/auth/login corps vide : 422 du backend" 422 "$(c -X POST -H 'Content-Type: application/json' -d '{}' "$BASE/api/auth/login")"
c -X POST -H 'Content-Type: application/json' -d "{\"username\":\"agent1\",\"password\":\"$STAFF_PASSWORD\"}" "$BASE/api/auth/login" >/dev/null
TOKEN2="$(jget "$TMP/b" "d['access_token']")"

echo "== 5. DAB : nginx -> signer -> backend"
CH_AMOUNT=500.00
code="$(c -X POST -H 'Content-Type: application/json' -d "{\"identifier\":\"$CLIENT_ID\",\"amount\":\"$CH_AMOUNT\"}" "$BASE/api/atm/auth/challenge")"
eq "POST /api/atm/auth/challenge" 200 "$code"
CHAL="$(jget "$TMP/b" "d['challenge_id']")"; ACC="$(jget "$TMP/b" "d['account_id']")"
verify() {
  c -X POST --form-string "client_id=$CLIENT_ID" --form-string "challenge_id=$1" \
    -F "face_image=@$2;type=image/png" -F "fingerprint_image=@$3;type=image/png" "$BASE/api/atm/verify"
}
eq "POST /api/atm/verify (multipart)" 200 "$(verify "$CHAL" "$FACE_VER" "$FP_VER")"
eq "  decision accepted" accepted "$(jget "$TMP/b" "d['decision']")"
eq "  totp_required faux (500 DH)" False "$(jget "$TMP/b" "d['totp_required']")"
VID="$(jget "$TMP/b" "d['verification_id']")"
hasnt "  aucun score dans la reponse" "score" "$TMP/b"
IDEM="lot3-$RANDOM$RANDOM$RANDOM"
auth() {
  c -X POST -H 'Content-Type: application/json' -d "{\"client_id\":\"$CLIENT_ID\",\"account_id\":\"$ACC\",\"amount\":\"$1\",\"challenge_id\":\"$2\",\"session_id\":\"$3\",\"idempotency_key\":\"$4\"}" "$BASE/api/atm/withdrawals/authorize"
}
eq "POST /api/atm/withdrawals/authorize 500.00" 200 "$(auth 500.00 "$CHAL" "$VID" "$IDEM")"
TX1="$(jget "$TMP/b" "d['transaction_id']")"; cat "$TMP/b"; echo
eq "  retry idempotent : meme transaction" "$TX1" "$(auth 500.00 "$CHAL" "$VID" "$IDEM" >/dev/null; jget "$TMP/b" "d['transaction_id']")"
code="$(verify "$CHAL" "$FACE_VER" "$FP_VER")"
eq "rejeu du defi (second /verify avec le meme challenge_id) : 409" 409 "$code"; cat "$TMP/b"; echo
eq "  code JSON du backend preserve" challenge_used_or_expired "$(jget "$TMP/b" "d['detail']['code']" 2>/dev/null)"
# 1000 DH : TOTP
c -X POST -H 'Content-Type: application/json' -d "{\"identifier\":\"$CLIENT_ID\",\"amount\":\"1000.00\"}" "$BASE/api/atm/auth/challenge" >/dev/null
CHAL2="$(jget "$TMP/b" "d['challenge_id']")"; ACC2="$(jget "$TMP/b" "d['account_id']")"
verify "$CHAL2" "$FACE_VER" "$FP_VER" >/dev/null; VID2="$(jget "$TMP/b" "d['verification_id']")"
eq "  verify 1000 DH : totp_required" True "$(jget "$TMP/b" "d['totp_required']")"
IDEM2="lot3-$RANDOM$RANDOM$RANDOM"
auth1000() { c -X POST -H 'Content-Type: application/json' -d "{\"client_id\":\"$CLIENT_ID\",\"account_id\":\"$ACC2\",\"amount\":\"1000.00\",\"challenge_id\":\"$CHAL2\",\"session_id\":\"$VID2\",\"idempotency_key\":\"$IDEM2\"}" "$BASE/api/atm/withdrawals/authorize"; }
eq "authorize 1000 DH sans TOTP : 403" 403 "$(auth1000)"
eq "  code totp_required" totp_required "$(jget "$TMP/b" "d['detail']['code']")"
CODE_TOTP="$(cd "$ROOT" && "$PYTHON" -c "from security.totp.totp_service import totp;print(totp('$TOTP_SECRET'))" 2>"$TMP/totp.err")"
if [ -z "$CODE_TOTP" ]; then bad "calcul du code TOTP impossible : PYTHON ($PYTHON) doit importer security.* depuis $ROOT"; cat "$TMP/totp.err"; fi
eq "POST /api/atm/auth/totp/verify" 200 "$(c -X POST -H 'Content-Type: application/json' -d "{\"session_id\":\"$VID2\",\"code\":\"$CODE_TOTP\"}" "$BASE/api/atm/auth/totp/verify")"
eq "authorize 1000 DH apres TOTP" 200 "$(auth1000)"
# Methodes, chemins, query
eq "GET /api/atm/auth/challenge : 405" 405 "$(c "$BASE/api/atm/auth/challenge")"
has "  Allow: POST" "^allow: POST" "$TMP/h"
eq "  code JSON" method_not_allowed "$(jget "$TMP/b" "d['detail']['code']")"
eq "GET /api/atm/clients : 404" 404 "$(c "$BASE/api/atm/clients")"
eq "GET /api/atm/admin/status : 404 (jamais relaye cote DAB)" 404 "$(c "$BASE/api/atm/admin/status")"
eq "POST /api/atm/identify : 404 (identification 1:N jamais relayee cote DAB)" 404 "$(c -X POST "$BASE/api/atm/identify")"
eq "POST /api/atm/clients : 404" 404 "$(c -X POST "$BASE/api/atm/clients")"
eq "POST /api/atm/auth/challenge/ (barre finale) : 404" 404 "$(c -X POST "$BASE/api/atm/auth/challenge/")"
eq "POST /api/atm/auth/login (route personnel) : 404" 404 "$(c -X POST -d '{}' "$BASE/api/atm/auth/login")"
eq "POST /api/atm/auth/challenge?x=1 : query signee et transmise (200)" 200 "$(c -X POST -H 'Content-Type: application/json' -d "{\"identifier\":\"$CLIENT_ID\",\"amount\":\"10.00\"}" "$BASE/api/atm/auth/challenge?x=1")"
has "  corps du signer (challenge_id)" '"challenge_id"' "$TMP/b"
# En-tetes X-ATM-* forges : sans effet (le signer ecrase ; nginx supprime avant)
code="$(c -X POST -H 'Content-Type: application/json' -H 'X-ATM-ID: forge' -H 'X-ATM-Timestamp: 1' -H 'X-ATM-Nonce: forge' -H 'X-ATM-Signature: deadbeef' -H 'X-Transaction-Signature: deadbeef' -d "{\"identifier\":\"$CLIENT_ID\",\"amount\":\"10.00\"}" "$BASE/api/atm/auth/challenge")"
eq "X-ATM-* forges sur /api/atm : sans effet (le defi reussit avec l'identite du signer)" 200 "$code"

echo "== 6. Contournement du signer et routes non exposees"
for p in /api/auth/challenge /api/verify /api/auth/totp/verify /api/withdrawals/authorize; do
  eq "POST $p (backend reel) bloque par nginx" 403 "$(c -X POST -H 'Content-Type: application/json' -d '{}' "$BASE$p")"
  eq "  code JSON" forbidden "$(jget "$TMP/b" "d['detail']['code']")"
done
for p in /api/docs /api/redoc /api/openapi.json /api/docs/oauth2-redirect /docs /openapi.json /api /api/ /api/unknown /api/atm/ /api/atm/docs; do
  eq "GET $p non expose" 404 "$(c "$BASE$p")"
done
eq "POST //api//auth/challenge (barres doublees) bloque" 403 "$(c -X POST -d '{}' "$BASE//api//auth/challenge")"
eq "POST /api/auth%2Fchallenge (encodage decode puis bloque)" 403 "$(c -X POST -d '{}' "$BASE/api/auth%2Fchallenge")"
eq "POST /api/auth/./challenge bloque" 403 "$(c --path-as-is -X POST -d '{}' "$BASE/api/auth/./challenge")"
eq "GET /api/auth/me%0a (fin de ligne) non relaye" 404 "$(c -H "Authorization: Bearer $TOKEN2" "$BASE/api/auth/me%0a")"
eq "GET /api/clients/ (barre finale) non relaye" 404 "$(c -H "Authorization: Bearer $TOKEN2" "$BASE/api/clients/")"

echo "== 6b. URI ou Host invalides : 400 JSON de nginx (pas de 500 HTML)"
for spec in "POST|--path-as-is|$BASE/api/verify%00" "GET|--path-as-is|$BASE/api/clients/%zz" "GET|--path-as-is|$BASE/agency/%zz"; do
  IFS='|' read -r m o u <<<"$spec"
  eq "$m ${u#$BASE} : 400" 400 "$(c -X "$m" "$o" "$u")"
  has "  Content-Type JSON" "^content-type: application/json" "$TMP/h"
  eq "  code JSON bad_request" bad_request "$(jget "$TMP/b" "d['detail']['code']")"
done
eq "Host invalide ('a b', HTTP/1.1) : 400" 400 "$(c --http1.1 -H 'Host: a b' "$BASE/api/auth/me")"
has "  Content-Type JSON" "^content-type: application/json" "$TMP/h"
eq "  code JSON bad_request" bad_request "$(jget "$TMP/b" "d['detail']['code']")"
has "  Cache-Control no-store" "^cache-control: no-store" "$TMP/h"
docker logs lot3-nginx > "$TMP/log0" 2>&1
hasnt "journal : pas d'erreur 'empty URI' / 'named location' pour ces requetes" 'empty URI|named location|\[(error|crit|alert|emerg)\]' "$TMP/log0"

echo "== 6c. Redirection HTTP : Host forge"
r="$(curl -s -o /dev/null -w '%{redirect_url}' -H 'Host: evil.example' "http://localhost:$HTTP_PORT/agency/")"
eq "sans PUBLIC_HOST : le Host recu est reflete (comportement documente, a fixer en deploiement)" "https://evil.example:$HTTPS_PORT/agency/" "$r"
r="$(curl -s -o /dev/null -w '%{http_code} %{redirect_url}' -H 'Host: evil.example' "http://localhost:9081/agency/?a=1")"
eq "avec PUBLIC_HOST=example.test : Host forge ignore, Location fixe" "301 https://example.test:$HTTPS_PORT/agency/?a=1" "$r"

echo "== 6d. Listener mTLS (8443 dans le conteneur, 4 routes DAB seulement)"
# m : curl vers le listener mTLS ; code HTTP (000 si la connexion est refusee) dans $mcode, code curl dans $mrc.
m() { mcode="$(curl -sS --cacert "$CA" --max-time 30 -D "$TMP/h" -o "$TMP/b" -w '%{http_code}' "$@" 2>"$TMP/me")"; mrc=$?; }
CC=(--cert "$MTLS_DIR/client.crt" --key "$MTLS_DIR/client.key")
WC=(--cert "$MTLS_DIR/wrong-client.crt" --key "$MTLS_DIR/wrong-client.key")
CHJ=(-X POST -H 'Content-Type: application/json' -d "{\"identifier\":\"$CLIENT_ID\",\"amount\":\"10.00\"}")
refused() {  # $1 libelle ; refus = echec curl (alerte TLS) OU 400/496 genere par nginx, jamais une reponse du signer
  if [ "$mrc" -ne 0 ] || [ "$mcode" = 400 ] || [ "$mcode" = 496 ] || [ "$mcode" = 495 ]; then ok "$1 (curl $mrc, HTTP $mcode)"; else bad "$1 (curl $mrc, HTTP $mcode : requete acceptee)"; fi
}
m "${CHJ[@]}" "$MBASE/api/atm/auth/challenge"
refused "sans certificat client : refuse"
hasnt "  aucune reponse du signer (challenge_id absent)" "challenge_id" "$TMP/b"
m "${WC[@]}" "${CHJ[@]}" "$MBASE/api/atm/auth/challenge"
refused "certificat client d'une AUTRE AC : refuse"
hasnt "  aucune reponse du signer (challenge_id absent)" "challenge_id" "$TMP/b"
m "${CC[@]}" "${CHJ[@]}" "$MBASE/api/atm/auth/challenge"
eq "certificat valide, POST /api/atm/auth/challenge : atteint le signer (200)" 200 "$mcode"
has "  corps du signer (challenge_id)" "challenge_id" "$TMP/b"
m "${CC[@]}" -X POST -H 'Content-Type: application/json' -d '{}' "$MBASE/api/atm/auth/challenge"
if [ "$mrc" -eq 0 ] && [ "$mcode" != 400 ] && [ "$mcode" -ge 400 ] && [ "$mcode" -lt 500 ] 2>/dev/null; then ok "certificat valide, corps invalide : erreur 4xx du backend relayee (HTTP $mcode)"; else bad "certificat valide, corps invalide : attendu 4xx du backend non-400 nginx (HTTP $mcode)"; fi
has "  corps JSON de l'amont (detail)" '"detail"' "$TMP/b"
for p in /api/atm/verify /api/atm/auth/totp/verify /api/atm/withdrawals/authorize; do
  m "${CC[@]}" -X POST -H 'Content-Type: application/json' -d '{}' "$MBASE$p"
  if [ "$mrc" -eq 0 ] && [ "$mcode" != 404 ] && [ "$mcode" != 000 ] && [ "$mcode" != 502 ] && [ "$mcode" != 496 ]; then ok "certificat valide, POST $p : relaye vers le signer (HTTP $mcode)"; else bad "certificat valide, POST $p : non relaye (HTTP $mcode)"; fi
done
m "${CC[@]}" "$MBASE/api/atm/auth/challenge"
eq "certificat valide, GET sur une route DAB : 405 (meme logique que 443)" 405 "$mcode"
for p in /agency/ /atm/ /healthz /api/clients /api/auth/login /api/auth/challenge /api/atm/identify /api/atm/clients /api/docs /; do
  m "${CC[@]}" "$MBASE$p"; eq "certificat valide, GET $p (hors liste blanche DAB) : 404" 404 "$mcode"
done
m "${CC[@]}" -X POST -d '{}' "$MBASE/api/auth/login"; eq "certificat valide, POST /api/auth/login (personnel) : 404" 404 "$mcode"
m "${CC[@]}" "${CHJ[@]}" "$MBASE/api/atm/auth/challenge?x=1"; eq "certificat valide, query string signee et transmise : 200" 200 "$mcode"
m "${CC[@]}" --tlsv1.1 --tls-max 1.1 "$MBASE/api/atm/clients"
if [ "$mrc" -ne 0 ]; then ok "TLS 1.1 refuse sur le listener mTLS (curl $mrc)"; else bad "TLS 1.1 accepte sur le listener mTLS"; fi
eq "listener 443 inchange : GET /atm/ sans certificat client" 200 "$(c "$BASE/atm/")"
r="$(docker exec lot3-nginx nginx -T 2>/dev/null | grep -cE '^\s*ssl_verify_client on;')"
eq "ssl_verify_client on present une seule fois (443 sans mTLS)" 1 "$r"

echo "== 7. Tailles"
head -c $((23*1024*1024)) /dev/zero > "$TMP/big23"; head -c $((2*1024*1024)) /dev/zero > "$TMP/big2"; head -c $((10*1024*1024)) /dev/zero > "$TMP/big10"
eq "23 Mio sur /api/atm/verify : 413" 413 "$(c -X POST -H 'Content-Type: multipart/form-data; boundary=XYZ' --data-binary @"$TMP/big23" "$BASE/api/atm/verify")"
eq "  corps JSON payload_too_large" payload_too_large "$(jget "$TMP/b" "d['detail']['code']")"
eq "2 Mio sur /api/auth/login : 413" 413 "$(c -X POST -H 'Content-Type: application/json' --data-binary @"$TMP/big2" "$BASE/api/auth/login")"
eq "  corps JSON payload_too_large" payload_too_large "$(jget "$TMP/b" "d['detail']['code']")"
eq "23 Mio sur /api/enroll : 413" 413 "$(c -X POST -H "Authorization: Bearer $TOKEN2" -H 'Content-Type: multipart/form-data; boundary=XYZ' --data-binary @"$TMP/big23" "$BASE/api/enroll")"
eq "23 Mio sur PUT /api/templates/x : 413" 413 "$(c -X PUT -H "Authorization: Bearer $TOKEN2" -H 'Content-Type: multipart/form-data; boundary=XYZ' --data-binary @"$TMP/big23" "$BASE/api/templates/abc")"
code="$(c -X POST -H 'Content-Type: multipart/form-data; boundary=XYZ' --data-binary @"$TMP/big10" "$BASE/api/atm/verify")"
eq "10 Mio sur /api/atm/verify franchit nginx : 400 du backend (via signer)" 400 "$code"
eq "  message du backend, pas celui de nginx" "Invalid multipart data." "$(jget "$TMP/b" "d['detail']['message']")"
code="$(c -X POST -H "Authorization: Bearer $TOKEN2" -H 'Content-Type: multipart/form-data; boundary=XYZ' --data-binary @"$TMP/big10" "$BASE/api/enroll")"
eq "10 Mio sur /api/enroll franchit nginx : 400 du backend" 400 "$code"
eq "  message du backend, pas celui de nginx" "Invalid multipart data." "$(jget "$TMP/b" "d['detail']['message']")"

echo "== 8. En-tetes de securite"
for p in /agency/ /atm/ /api/auth/me /api/atm/clients /api/docs; do
  c "$BASE$p" >/dev/null
  echo "-- $p"; grep -iE '^(content-security|x-content|referrer|permissions|x-frame|cache-control|pragma|server|cross-origin|strict-transport)' "$TMP/h" | tr -d '\r'
  for h in Content-Security-Policy X-Content-Type-Options Referrer-Policy Permissions-Policy X-Frame-Options; do eq "  $p : un seul $h" 1 "$(hcount $h)"; done
  hasnt "  $p : pas de version nginx" '^server: nginx/' "$TMP/h"
done
for p in /api/auth/me /api/atm/clients; do
  c "$BASE$p" >/dev/null
  eq "  $p : un seul Cache-Control" 1 "$(hcount Cache-Control)"; has "  $p : Cache-Control no-store" "^cache-control: no-store" "$TMP/h"
  eq "  $p : un seul Pragma" 1 "$(hcount Pragma)"
done
c -X POST -H 'Content-Type: application/json' -d "{\"identifier\":\"$CLIENT_ID\",\"amount\":\"10.00\"}" "$BASE/api/atm/auth/challenge" >/dev/null
eq "  reponse signer : un seul Cache-Control" 1 "$(hcount Cache-Control)"; has "  reponse signer : no-store" "^cache-control: no-store" "$TMP/h"
eq "  reponse signer : un seul Pragma" 1 "$(hcount Pragma)"

echo "== 9. Stub d'echo : en-tetes recus par l'amont (nginx reel, upstream factice)"
FORGE=(-H 'X-ATM-ID: forge' -H 'X-ATM-ID: forge2' -H 'X-ATM-Timestamp: 1' -H 'X-ATM-Nonce: n' -H 'X-ATM-Signature: s' -H 'X-Transaction-Signature: t'
       -H 'X-Forwarded-For: 6.6.6.6' -H 'X-Real-IP: 7.7.7.7' -H 'Forwarded: for=8.8.8.8' -H 'X-Forwarded-Host: evil.example' -H 'X-Forwarded-Proto: http'
       -H 'Proxy: http://evil' -H 'Via: 1.1 evil' -H 'X-Original-URI: /evil' -H 'X-Rewrite-URL: /evil' -H 'X-Forwarded-Prefix: /evil' -H 'X-Forwarded-Server: evil' -H 'Authorization: Bearer sentinel-token' -H 'X-Supervisor-Approval: sentinel-approval')
ec() { curl -sS --cacert "$CA" --max-time 40 -o "$TMP/b" -w '%{http_code}' "$@"; }
hdrs() { jget "$TMP/b" "'\n'.join(d['rawHeaders'][i].lower()+'='+d['rawHeaders'][i+1] for i in range(0,len(d['rawHeaders']),2))" > "$TMP/up"; }
for spec in "GET /api/auth/me /auth/me" "POST /api/auth/login /auth/login" "POST /api/atm/auth/challenge /auth/challenge" "POST /api/atm/withdrawals/authorize /withdrawals/authorize"; do
  set -- $spec
  eq "echo $1 $2 : 200" 200 "$(ec -X "$1" "${FORGE[@]}" -H 'Content-Type: application/json' -d '{}' "$EBASE$2")"
  hdrs
  eq "  chemin recu par l'amont" "$3" "$(jget "$TMP/b" "d['url']")"
  hasnt "  aucun en-tete x-atm-* / x-transaction-signature recu" '^(x-atm-|x-transaction-signature)' "$TMP/up"
  hasnt "  ni valeur forgee (6.6.6.6, 7.7.7.7, 8.8.8.8, evil)" '(6\.6\.6\.6|7\.7\.7\.7|8\.8\.8\.8|evil)' "$TMP/up"
  has "  x-forwarded-proto=https" '^x-forwarded-proto=https$' "$TMP/up"
  eq "  un seul x-forwarded-for, sans virgule" 1 "$(grep -c '^x-forwarded-for=[0-9.]*$' "$TMP/up")"
  eq "  x-real-ip = x-forwarded-for" "$(grep '^x-forwarded-for=' "$TMP/up" | cut -d= -f2)" "$(grep '^x-real-ip=' "$TMP/up" | cut -d= -f2)"
  hasnt "  ni proxy:, forwarded:, via:, x-original-uri, x-rewrite-url, x-forwarded-prefix/server/host recus" '^(proxy|forwarded|via|x-original-uri|x-rewrite-url|x-forwarded-prefix|x-forwarded-server|x-forwarded-host)=' "$TMP/up"
  if [ "$1 $2" = "GET /api/auth/me" ] || [ "$2" = /api/auth/login ]; then
    has "  Authorization transmis" '^authorization=Bearer sentinel-token' "$TMP/up"
    has "  X-Supervisor-Approval transmis" '^x-supervisor-approval=sentinel-approval' "$TMP/up"
  fi
  cat "$TMP/up" | grep -E '^(host|x-forwarded|x-real|connection)' | tr '\n' ' '; echo
done
# Multipart : octets et Content-Type identiques
"$PYTHON" -I - "$FACE_VER" "$FP_VER" "$TMP/multipart.bin" <<'PY'
import sys
b = b"----lot3boundary7MA4YWxkTrZu0gW"
out = b""
for name, fn in (("face_image", sys.argv[1]), ("fingerprint_image", sys.argv[2])):
    out += b"--" + b + b'\r\nContent-Disposition: form-data; name="' + name.encode() + b'"; filename="x.png"\r\nContent-Type: image/png\r\n\r\n' + open(fn, "rb").read() + b"\r\n"
out += b'--' + b + b'\r\nContent-Disposition: form-data; name="client_id"\r\n\r\nabc\r\n--' + b + b"--\r\n"
open(sys.argv[3], "wb").write(out)
PY
CT='multipart/form-data; boundary=----lot3boundary7MA4YWxkTrZu0gW'
eq "echo multipart /api/atm/verify : 200" 200 "$(ec -X POST -H "Content-Type: $CT" --data-binary @"$TMP/multipart.bin" "$EBASE/api/atm/verify")"
hdrs
eq "  chemin /verify" /verify "$(jget "$TMP/b" "d['url']")"
eq "  octets du corps identiques (sha256)" "$(sha256sum "$TMP/multipart.bin" | cut -d' ' -f1)" "$(jget "$TMP/b" "d['bodySha256']")"
eq "  Content-Type et frontiere intacts" "content-type=$CT" "$(grep '^content-type=' "$TMP/up")"
eq "  content-length = taille du fichier" "$(stat -c %s "$TMP/multipart.bin")" "$(grep '^content-length=' "$TMP/up" | cut -d= -f2)"
eq "echo multipart 10 Mio /api/atm/verify : 200 (octets identiques)" 200 "$(ec -X POST -H "Content-Type: $CT" --data-binary @"$TMP/big10" "$EBASE/api/atm/verify")"
eq "  sha256 10 Mio" "$(sha256sum "$TMP/big10" | cut -d' ' -f1)" "$(jget "$TMP/b" "d['bodySha256']")"
# Erreurs preservees, politique de cache unique
c2() { curl -sS --cacert "$CA" --max-time 40 -D "$TMP/h" -o "$TMP/b" -w '%{http_code}' "$@"; }
eq "echo 429 amont relaye" 429 "$(c2 -H 'X-Echo-Status: 429' "$EBASE/api/auth/me")"
has "  Retry-After: 7 preserve" "^retry-after: 7" "$TMP/h"; eq "  code amont preserve" echo_error "$(jget "$TMP/b" "d['detail']['code']")"
eq "echo 401 amont relaye" 401 "$(c2 -H 'X-Echo-Status: 401' "$EBASE/api/auth/me")"
has "  WWW-Authenticate preserve" "^www-authenticate: Bearer" "$TMP/h"
eq "echo 502 genere par l'amont (signer) relaye tel quel" 502 "$(c2 -H 'X-Echo-Status: 502' -X POST -H 'Content-Type: application/json' -d '{}' "$EBASE/api/atm/auth/challenge")"
eq "  corps de l'amont (pas celui de nginx)" echo_error "$(jget "$TMP/b" "d['detail']['code']")"
eq "  un seul Cache-Control (no-store), pas celui de l'amont" 1 "$(hcount Cache-Control)"; hasnt "  pas de max-age=60 amont" "max-age=60" "$TMP/h"
eq "  un seul Pragma" 1 "$(hcount Pragma)"; hasnt "  pas de x-powered-by amont" "^x-powered-by" "$TMP/h"
# Limiteur nginx du login (le stub ne limite rien) : rafale
codes=""; for i in $(seq 1 60); do codes="$codes $(curl -s --cacert "$CA" -o /dev/null -w '%{http_code}' -X POST -H 'Content-Type: application/json' -d '{}' "$EBASE/api/auth/login")"; done
n429="$(echo $codes | tr ' ' '\n' | grep -c 429)"
if [ "$n429" -gt 0 ]; then ok "limit_req login : $n429 reponses 429 sur 60 requetes en rafale"; else bad "aucun 429 en rafale sur le login"; fi
curl -s --cacert "$CA" -D "$TMP/h" -o "$TMP/b" -X POST -H 'Content-Type: application/json' -d '{}' "$EBASE/api/auth/login" >/dev/null
has "  429 de nginx : Retry-After: 2" "^retry-after: 2" "$TMP/h"
# Amont indisponible : 502/504 JSON de nginx
docker stop lot3-echo >/dev/null
code="$(c2 "$EBASE/api/auth/me")"
if [ "$code" = 502 ] || [ "$code" = 504 ]; then ok "amont arrete : $code genere par nginx"; else bad "amont arrete : code $code"; fi
eq "  corps JSON upstream_unavailable" upstream_unavailable "$(jget "$TMP/b" "d['detail']['code']")"
has "  Cache-Control no-store" "^cache-control: no-store" "$TMP/h"

if [ -n "${BAD_FACE:-}" ] && [ -n "${BAD_FP:-}" ]; then
  echo "== 10. 429 fallback_required (backend reel, 3 echecs biometriques)"
  c -X POST -H 'Content-Type: application/json' -d "{\"username\":\"agent1\",\"password\":\"$STAFF_PASSWORD\"}" "$BASE/api/auth/login" >/dev/null
  TOKEN3="$(jget "$TMP/b" "d['access_token']")"
  c -X POST -H "Authorization: Bearer $TOKEN3" --form-string first_name=Demo --form-string last_name=Lot3b --form-string "cnie=LOT3B-$RANDOM$RANDOM" \
    --form-string phone=000000000 --form-string email=fake2@example.test --form-string consent=true \
    -F "face_image=@$FACE_ENR;type=image/png" -F "fingerprint_image=@$FP_ENR;type=image/png" "$BASE/api/enroll" >/dev/null
  CLIENT_ID="$(jget "$TMP/b" "d['client_id']")"
  for i in 1 2 3; do
    c -X POST -H 'Content-Type: application/json' -d "{\"identifier\":\"$CLIENT_ID\",\"amount\":\"10.00\"}" "$BASE/api/atm/auth/challenge" >/dev/null
    verify "$(jget "$TMP/b" "d['challenge_id']")" "$BAD_FACE" "$BAD_FP" >/dev/null
  done
  code="$(c -X POST -H 'Content-Type: application/json' -d "{\"identifier\":\"$CLIENT_ID\",\"amount\":\"10.00\"}" "$BASE/api/atm/auth/challenge")"
  eq "3 echecs puis defi : 429" 429 "$code"
  eq "  code fallback_required preserve" fallback_required "$(jget "$TMP/b" "d['detail']['code']")"
  has "  Retry-After relaye par signer et nginx" "^retry-after: [0-9]+" "$TMP/h"
else
  skip "429 fallback_required (BAD_FACE/BAD_FP non fournis)"
fi

echo "== 11. Journaux (nginx -> docker logs)"
docker logs lot3-nginx > "$TMP/log" 2>&1
wc -l < "$TMP/log" | xargs echo "lignes de journal :"
grep -aE '"POST /api/auth/login"|"GET /api/clients"|"POST /api/atm/verify"' "$TMP/log" | head -4
has "journal d'acces : chemin public /api/... (pas le chemin reecrit)" '"GET /api/clients"' "$TMP/log"
hasnt "journal d'acces : aucun chemin reecrit nu (\"GET /clients\", \"POST /auth/login\")" '"(GET|POST) /(clients|auth/login|auth/me|enroll)"' "$TMP/log"
hasnt "aucun jeton Bearer / JWT (eyJ...) dans le journal" 'eyJ|Bearer' "$TMP/log"
hasnt "aucune chaine de requete (QS_SENTINEL, ?limit=, ?x=1)" 'QS_SENTINEL|\?limit|\?x=1|\?' "$TMP/log"
hasnt "aucun code TOTP (${CODE_TOTP:-none})" "[^0-9]${CODE_TOTP:-none}[^0-9]" "$TMP/log"
hasnt "aucun mot de passe ni secret DAB" "$STAFF_PASSWORD" "$TMP/log"
hasnt "aucun en-tete X-ATM / Authorization journalise" 'x-atm|authorization|x-supervisor' "$TMP/log"
docker logs lot3-nginx-echo > "$TMP/log2" 2>&1
hasnt "stub : aucun jeton forge ('sentinel-token') dans le journal" 'sentinel-token|sentinel-approval' "$TMP/log2"
docker logs lot3-nginx-echo 2>&1 | grep -E "\[(warn|error|crit)\]" | head -3 | sed 's/^/  (journal d erreurs du stub) /'

echo
echo "Bilan : $pass reussis, $failn echoues, $skipn ignores"
[ "$failn" -eq 0 ]
