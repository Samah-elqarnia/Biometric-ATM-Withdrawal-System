#!/usr/bin/env bash
# Verification de fumee REELLE de la pile Docker Compose (projet atmdemo, donnees FICTIVES).
#
#   deploy/compose-smoke.sh
#
# Prerequis : pile demarree (docker compose up -d, tous les services healthy), .env present,
# certificats de test (deploy/nginx/gen-certs.sh), curl, openssl, docker, et un python avec le
# depot importable (par defaut .venv/bin/python, sinon python3 ; variable PYTHON) pour generer
# des captures SYNTHETIQUES et calculer le code TOTP. Aucun secret en dur : lu dans .env (jamais
# affiche). Le script ne cree que des clients fictifs (CNIE SMOKE-...) dans la base de
# DEMONSTRATION et n'ecrit que dans un repertoire temporaire jetable. Il ne contourne aucune
# protection. Code de retour : 0 si toutes les assertions passent, 1 sinon, 2 si un prerequis manque.
set -uo pipefail

HERE="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
ROOT="$(cd "$HERE/.." && pwd)"
cd "$ROOT" || exit 2
export PYTHONDONTWRITEBYTECODE=1
PYTHON="${PYTHON:-}"
if [ -z "$PYTHON" ]; then
  if [ -x "$ROOT/.venv/bin/python" ]; then PYTHON="$ROOT/.venv/bin/python"; else PYTHON=python3; fi
fi
ENVFILE="${ENVFILE:-$ROOT/.env}"
[ -r "$ENVFILE" ] || { echo "$ENVFILE introuvable : lancer deploy/gen-env.sh" >&2; exit 2; }
CA="${CA:-$ROOT/deploy/nginx/certs/ca.crt}"
[ -r "$CA" ] || { echo "$CA introuvable : lancer deploy/nginx/gen-certs.sh" >&2; exit 2; }

# Lecture de cles precises dans .env (sans source, sans eval).
envval() { grep -m1 "^$1=" "$ENVFILE" | cut -d= -f2- | sed -e "s/^'//" -e "s/'\$//"; }
STAFF_PASSWORD="$(envval SEED_STAFF_PASSWORD)"
HOST="${PUBLIC_HOST:-$(envval PUBLIC_HOST)}"; HOST="${HOST:-localhost}"
HTTPS_PORT="${PUBLIC_HTTPS_PORT:-$(envval PUBLIC_HTTPS_PORT)}"; HTTPS_PORT="${HTTPS_PORT:-8443}"
HTTP_PORT="${PUBLIC_HTTP_PORT:-$(envval PUBLIC_HTTP_PORT)}"; HTTP_PORT="${HTTP_PORT:-8081}"
NGINX_IP="${NGINX_IP:-$(envval NGINX_IP)}"; NGINX_IP="${NGINX_IP:-172.28.10.10}"
METRICS="${ENABLE_EVALUATION_METRICS:-$(envval ENABLE_EVALUATION_METRICS)}"; METRICS="${METRICS:-0}"
INITIAL_BALANCE="${DEMO_INITIAL_BALANCE:-$(envval DEMO_INITIAL_BALANCE)}"; INITIAL_BALANCE="${INITIAL_BALANCE:-5000.00}"
[ -n "$STAFF_PASSWORD" ] || { echo "SEED_STAFF_PASSWORD absent de $ENVFILE" >&2; exit 2; }
BASE="https://$HOST:$HTTPS_PORT"
RESOLVE=(--resolve "$HOST:$HTTPS_PORT:127.0.0.1")

TMP="$(mktemp -d)"
trap 'rm -rf "$TMP"' EXIT
pass=0; failn=0
ok()  { pass=$((pass+1)); printf '[ok]   %s\n' "$1"; }
bad() { failn=$((failn+1)); printf '[FAIL] %s\n' "$1"; }
eq()  { if [ "$2" = "$3" ]; then ok "$1 (= $3)"; else bad "$1 (attendu '$2', obtenu '$3')"; fi; }
# c : curl vers l'origine publique, certificat verifie (jamais -k). En-tetes -> $TMP/h, corps -> $TMP/b.
c()    { curl -sS "${RESOLVE[@]}" --cacert "$CA" --max-time 60 -D "$TMP/h" -o "$TMP/b" -w '%{http_code}' "$@" 2>"$TMP/curl.err" || true; }
jget() { "$PYTHON" -I -c 'import json,sys;d=json.load(open(sys.argv[1]));print(eval(sys.argv[2]))' "$1" "$2" 2>/dev/null; }
auth() { printf 'Authorization: Bearer %s' "$1"; }
dc()   { docker compose "$@"; }

for t in curl openssl docker; do command -v "$t" >/dev/null || { echo "$t requis" >&2; exit 2; }; done

echo "== 0. Etat de la pile"
for svc in db backend atm-signer nginx; do
  cid="$(dc ps -q "$svc" 2>/dev/null)"
  st=""
  for _ in $(seq 1 30); do  # attente maximale 60 s : un service peut etre encore en "starting"
    st="$([ -n "$cid" ] && docker inspect -f '{{.State.Health.Status}}' "$cid" 2>/dev/null)"
    [ "$st" = "starting" ] || break
    sleep 2
  done
  eq "service $svc healthy" healthy "$st"
done
mig="$(dc ps -a -q migrate 2>/dev/null)"
eq "migrate termine avec le code 0" "exited 0" "$([ -n "$mig" ] && docker inspect -f '{{.State.Status}} {{.State.ExitCode}}' "$mig")"

echo "== 1. HTTPS et redirection"
eq "GET /agency/ (certificat verifie par ca.crt)" 200 "$(c "$BASE/agency/")"
eq "GET /atm/" 200 "$(c "$BASE/atm/")"
eq "GET /healthz" 200 "$(c "$BASE/healthz")"
eq "GET /api/openapi.json masque par nginx" 404 "$(c "$BASE/api/openapi.json")"
loc() { grep -i '^location:' "$TMP/h" | tr -d '\r' | sed 's/^[Ll]ocation: //'; }
code="$(curl -sS --resolve "$HOST:$HTTP_PORT:127.0.0.1" --max-time 20 -o /dev/null -D "$TMP/h" -w '%{http_code}' "http://$HOST:$HTTP_PORT/agency/")"
eq "HTTP $HTTP_PORT : redirection permanente" 301 "$code"
eq "  Location vers l'origine HTTPS publique" "https://$HOST:$HTTPS_PORT/agency/" "$(loc)"
curl -sS --resolve "$HOST:$HTTP_PORT:127.0.0.1" --max-time 20 -o /dev/null -D "$TMP/h" -H 'Host: evil.example' "http://$HOST:$HTTP_PORT/x"
eq "  Host forge ignore (PUBLIC_HOST impose)" "https://$HOST:$HTTPS_PORT/x" "$(loc)"

echo "== 2. Personnel : connexion, /auth/me"
login() { c -X POST -H 'Content-Type: application/json' -d "{\"username\":\"$1\",\"password\":\"$2\"}" "$BASE/api/auth/login"; }
eq "login avec un mauvais mot de passe" 401 "$(login agent1 'mauvais-mot-de-passe-test')"
eq "login agent1" 200 "$(login agent1 "$STAFF_PASSWORD")"; AGENT="$(jget "$TMP/b" "d['access_token']")"
eq "GET /api/auth/me" 200 "$(c -H "$(auth "$AGENT")" "$BASE/api/auth/me")"
eq "  role agent" agent "$(jget "$TMP/b" "d['role']")"
eq "GET /api/auth/me sans jeton" 401 "$(c "$BASE/api/auth/me")"

echo "== 3. Enrolement (captures synthetiques)"
IMG="$TMP/img"; mkdir -p "$IMG"
if ! "$PYTHON" -W ignore::UserWarning -c "
import sys
from biometrics.evaluation.experiments import generate_capture as g
d=sys.argv[1]
for name,ident,cap in (('a_enr',101,1000),('a_ver',101,1001),('b_enr',102,1000),('bad',155,1)):
    for mod,short in (('face','face'),('fingerprint','fp')):
        open(f'{d}/{name}_{short}.png','wb').write(g(ident,cap,mod))
" "$IMG"; then echo "generation des captures impossible (PYTHON=$PYTHON doit importer biometrics)" >&2; exit 2; fi
enroll() {  # $1 = prefixe d'images, $2 = CNIE
  c -X POST -H "$(auth "$AGENT")" --form-string first_name=Demo --form-string last_name=Smoke \
    --form-string "cnie=$2" --form-string phone=000000000 --form-string email=fake@example.test \
    --form-string consent=true -F "face_image=@$IMG/$1_face.png;type=image/png" \
    -F "fingerprint_image=@$IMG/$1_fp.png;type=image/png" "$BASE/api/enroll"
}
CNIE_A="SMOKE-$RANDOM$RANDOM"; CNIE_B="SMOKE-$RANDOM$RANDOM"
eq "POST /api/enroll client A" 201 "$(enroll a_enr "$CNIE_A")"
CLIENT_A="$(jget "$TMP/b" "d['client_id']")"; TOTP_URI="$(jget "$TMP/b" "d['totp_uri']")"
eq "  client_id et totp_uri presents" yes "$([ -n "$CLIENT_A" ] && [ "${TOTP_URI#otpauth://}" != "$TOTP_URI" ] && echo yes || echo no)"
TOTP_SECRET="$("$PYTHON" -I -c 'import sys,urllib.parse as u;print(u.parse_qs(u.urlparse(sys.argv[1]).query)["secret"][0])' "$TOTP_URI" 2>/dev/null)"
eq "POST /api/enroll client B" 201 "$(enroll b_enr "$CNIE_B")"
CLIENT_B="$(jget "$TMP/b" "d['client_id']")"
eq "POST /api/enroll CNIE deja enrolee" 409 "$(enroll a_enr "$CNIE_A")"

echo "== 4. DAB : retrait nominal (nginx -> signer -> backend)"
challenge() { c -X POST -H 'Content-Type: application/json' -d "{\"identifier\":\"$1\",\"amount\":\"$2\"}" "$BASE/api/atm/auth/challenge"; }
verify() {  # $1 client, $2 defi, $3 prefixe d'images
  c -X POST --form-string "client_id=$1" --form-string "challenge_id=$2" \
    -F "face_image=@$IMG/$3_face.png;type=image/png" -F "fingerprint_image=@$IMG/$3_fp.png;type=image/png" "$BASE/api/atm/verify"
}
authorize() {  # client compte montant defi session idem
  c -X POST -H 'Content-Type: application/json' -d "{\"client_id\":\"$1\",\"account_id\":\"$2\",\"amount\":\"$3\",\"challenge_id\":\"$4\",\"session_id\":\"$5\",\"idempotency_key\":\"$6\"}" "$BASE/api/atm/withdrawals/authorize"
}
eq "POST /api/atm/auth/challenge (signature HMAC par le signer)" 200 "$(challenge "$CLIENT_A" 500.00)"
CHAL="$(jget "$TMP/b" "d['challenge_id']")"; ACC_A="$(jget "$TMP/b" "d['account_id']")"
eq "POST /api/atm/verify (visage + empreinte du client)" 200 "$(verify "$CLIENT_A" "$CHAL" a_ver)"
eq "  decision accepted" accepted "$(jget "$TMP/b" "d['decision']")"
VID="$(jget "$TMP/b" "d['verification_id']")"
eq "  aucun score dans la reponse" yes "$(grep -qi score "$TMP/b" && echo no || echo yes)"
eq "POST /api/atm/withdrawals/authorize 500.00" 200 "$(authorize "$CLIENT_A" "$ACC_A" 500.00 "$CHAL" "$VID" "smoke-$RANDOM$RANDOM")"
eq "  statut du retrait" accepted "$(jget "$TMP/b" "d['status']")"
eq "  montant" 500.00 "$(jget "$TMP/b" "d['amount']")"
eq "rejeu du defi" 409 "$(verify "$CLIENT_A" "$CHAL" a_ver)"
# Retrait au-dela du seuil TOTP
eq "challenge 1000.00" 200 "$(challenge "$CLIENT_A" 1000.00)"
CHAL2="$(jget "$TMP/b" "d['challenge_id']")"; ACC2="$(jget "$TMP/b" "d['account_id']")"
verify "$CLIENT_A" "$CHAL2" a_ver >/dev/null
eq "  verify : totp_required" True "$(jget "$TMP/b" "d['totp_required']")"
VID2="$(jget "$TMP/b" "d['verification_id']")"; IDEM2="smoke-$RANDOM$RANDOM"
eq "  authorize 1000.00 sans TOTP" 403 "$(authorize "$CLIENT_A" "$ACC2" 1000.00 "$CHAL2" "$VID2" "$IDEM2")"
eq "  code totp_required" totp_required "$(jget "$TMP/b" "d['detail']['code']")"
CODE_TOTP="$("$PYTHON" -c "from security.totp.totp_service import totp;print(totp('$TOTP_SECRET'))" 2>/dev/null)"
eq "  POST /api/atm/auth/totp/verify" 200 "$(c -X POST -H 'Content-Type: application/json' -d "{\"session_id\":\"$VID2\",\"code\":\"$CODE_TOTP\"}" "$BASE/api/atm/auth/totp/verify")"
eq "  authorize 1000.00 apres TOTP" 200 "$(authorize "$CLIENT_A" "$ACC2" 1000.00 "$CHAL2" "$VID2" "$IDEM2")"
c -H "$(auth "$AGENT")" "$BASE/api/clients/$CLIENT_A" >/dev/null
BAL_EXPECTED="$("$PYTHON" -I -c 'import sys;from decimal import Decimal as D;print(D(sys.argv[1])-D("1500.00"))' "$INITIAL_BALANCE")"
eq "solde fictif apres 500.00 + 1000.00 (initial $INITIAL_BALANCE)" "$BAL_EXPECTED" "$(jget "$TMP/b" "d['balance']")"

echo "== 5. Refus biometrique, 429 fallback_required, secours"
eq "challenge client B" 200 "$(challenge "$CLIENT_B" 200.00)"
ACC_B="$(jget "$TMP/b" "d['account_id']")"; CH_B="$(jget "$TMP/b" "d['challenge_id']")"
code="$(verify "$CLIENT_B" "$CH_B" bad)"
eq "faux visage / fausse empreinte : refus (1/3)" "200 rejected" "$code $(jget "$TMP/b" "d.get('decision')")"
for i in 2 3; do
  cc="$(challenge "$CLIENT_B" 200.00)"
  if [ "$cc" = 200 ]; then
    CH_B="$(jget "$TMP/b" "d['challenge_id']")"; code="$(verify "$CLIENT_B" "$CH_B" bad)"
    eq "faux visage / fausse empreinte : refus ($i/3)" "200 rejected" "$code $(jget "$TMP/b" "d.get('decision')")"
  else eq "challenge $i/3" 200 "$cc"; fi
done
eq "defi suivant : 429" 429 "$(challenge "$CLIENT_B" 200.00)"
eq "  code fallback_required" fallback_required "$(jget "$TMP/b" "d['detail']['code']")"
eq "  Retry-After present" yes "$(grep -qi '^retry-after:' "$TMP/h" && echo yes || echo no)"
eq "login supervisor1" 200 "$(login supervisor1 "$STAFF_PASSWORD")"; SUP="$(jget "$TMP/b" "d['access_token']")"
IDEM_ALT="smoke-alt-$RANDOM$RANDOM"
APPROVAL_BODY="{\"client_id\":\"$CLIENT_B\",\"account_id\":\"$ACC_B\",\"amount\":\"300.00\",\"idempotency_key\":\"$IDEM_ALT\",\"cnie_checked\":true}"
eq "retrait alternatif SANS approbation" 401 "$(c -X POST -H "$(auth "$AGENT")" -H 'Content-Type: application/json' -d "$APPROVAL_BODY" "$BASE/api/withdrawals/alternative")"
eq "agent : /api/auth/approval refuse (role)" 403 "$(c -X POST -H "$(auth "$AGENT")" -H 'Content-Type: application/json' -d "$APPROVAL_BODY" "$BASE/api/auth/approval")"
eq "superviseur : POST /api/auth/approval" 200 "$(c -X POST -H "$(auth "$SUP")" -H 'Content-Type: application/json' -d "$APPROVAL_BODY" "$BASE/api/auth/approval")"
APPROVAL="$(jget "$TMP/b" "d['approval_token']")"
eq "agent : /api/withdrawals/alternative avec X-Supervisor-Approval" 200 "$(c -X POST -H "$(auth "$AGENT")" -H "X-Supervisor-Approval: $APPROVAL" -H 'Content-Type: application/json' -d "$APPROVAL_BODY" "$BASE/api/withdrawals/alternative")"
eq "  montant" 300.00 "$(jget "$TMP/b" "d['amount']")"

echo "== 6. Auditeur et administrateur"
eq "login auditor1" 200 "$(login auditor1 "$STAFF_PASSWORD")"; AUD="$(jget "$TMP/b" "d['access_token']")"
eq "GET /api/audit/events" 200 "$(c -H "$(auth "$AUD")" "$BASE/api/audit/events?limit=5")"
c -H "$(auth "$AUD")" "$BASE/api/audit/integrity" >/dev/null
eq "GET /api/audit/integrity : valid" True "$(jget "$TMP/b" "d['valid']")"
echo "       integrite : $(head -c 200 "$TMP/b")"
eq "auditeur : /api/clients refuse" 403 "$(c -H "$(auth "$AUD")" "$BASE/api/clients?limit=1")"
eq "login admin1" 200 "$(login admin1 "$STAFF_PASSWORD")"; ADM="$(jget "$TMP/b" "d['access_token']")"
if [ "$METRICS" = 1 ]; then eq "GET /api/metrics (ENABLE_EVALUATION_METRICS=1)" 200 "$(c -H "$(auth "$ADM")" "$BASE/api/metrics")"
else eq "GET /api/metrics (ENABLE_EVALUATION_METRICS=0)" 404 "$(c -H "$(auth "$ADM")" "$BASE/api/metrics")"; fi
eq "POST /api/auth/logout agent" 200 "$(c -X POST -H "$(auth "$AGENT")" "$BASE/api/auth/logout")"
eq "  jeton revoque" 401 "$(c -H "$(auth "$AGENT")" "$BASE/api/auth/me")"

echo "== 7. Isolation reseau"
pub="$(docker ps --filter "label=com.docker.compose.project=atmdemo" --format '{{.Names}}|{{.Ports}}' | grep -E '\|.*(0\.0\.0\.0|127\.0\.0\.1|\[::\]):[0-9]+->' | cut -d'|' -f1 | sort -u | tr '\n' ' ')"
eq "seul nginx publie un port sur l'hote" "atmdemo-nginx-1 " "$pub"
for p in 8000 8080; do
  if (exec 3<>/dev/tcp/127.0.0.1/$p) 2>/dev/null; then bad "hote : le port $p repond"; else ok "hote : connexion refusee sur 127.0.0.1:$p"; fi
done
eq "db : aucun port hote publie" 0 "$(docker inspect -f '{{json .NetworkSettings.Ports}}' "$(dc ps -q db)" | grep -c HostPort)"
eq "IP de nginx sur le reseau internal = $NGINX_IP" "$NGINX_IP" "$(docker inspect -f '{{(index .NetworkSettings.Networks "atmdemo_internal").IPAddress}}' "$(dc ps -q nginx)")"
for n in internal db-net; do
  eq "reseau $n : internal" true "$(docker network inspect -f '{{.Internal}}' "atmdemo_$n")"
done
PYTCP='import socket,sys
s=socket.socket(); s.settimeout(3)
try:
    s.connect((sys.argv[1], int(sys.argv[2]))); print("open")
except Exception as e:
    print("closed")'
eq "backend -> db:5432 joignable" open "$(dc exec -T backend python -c "$PYTCP" db 5432 2>/dev/null)"
eq "nginx : le nom db ne se resout pas" unresolved "$(dc exec -T nginx sh -c 'getent hosts db >/dev/null 2>&1 && echo resolved || echo unresolved')"
DBIP="$(docker inspect -f '{{(index .NetworkSettings.Networks "atmdemo_db-net").IPAddress}}' "$(dc ps -q db)")"
eq "nginx -> IP de db:5432 : injoignable" closed "$(dc exec -T nginx sh -c "nc -z -w 2 $DBIP 5432 >/dev/null 2>&1 && echo open || echo closed")"
eq "atm-signer : le nom db ne se resout pas" unresolved "$(dc exec -T atm-signer node -e "require('dns').lookup('db',e=>console.log(e?'unresolved':'resolved'))" 2>/dev/null)"
eq "atm-signer -> IP de db:5432 : injoignable" closed "$(dc exec -T atm-signer node -e "const s=require('net').connect({host:'$DBIP',port:5432,timeout:3000});s.on('connect',()=>{console.log('open');process.exit(0)});s.on('error',()=>{console.log('closed');process.exit(0)});s.on('timeout',()=>{console.log('closed');process.exit(0)})" 2>/dev/null)"
eq "backend : pas d'acces Internet (reseaux internal)" closed "$(dc exec -T backend python -c "$PYTCP" 1.1.1.1 443 2>/dev/null)"
eq "nginx -> atm-signer:8080 joignable" open "$(dc exec -T nginx sh -c 'nc -z -w 2 atm-signer 8080 && echo open || echo closed')"

echo "== 8. X-Forwarded-For forge"
since="$(date -u +%Y-%m-%dT%H:%M:%SZ)"
c -H 'X-Forwarded-For: 6.6.6.6' -H 'X-Real-IP: 7.7.7.7' -H 'Forwarded: for=8.8.8.8' "$BASE/api/auth/me" >/dev/null
sleep 1
blog="$(dc logs --no-log-prefix --since "$since" backend 2>/dev/null | grep 'GET /auth/me' | tail -1)"
echo "       journal backend (derniere ligne /auth/me) : $blog"
eq "l'IP forgee n'atteint pas le backend" yes "$(echo "$blog" | grep -qE '6\.6\.6\.6|7\.7\.7\.7|8\.8\.8\.8' && echo no || echo yes)"
eq "le backend voit l'IP du client transmise par nginx, pas celle de nginx (--proxy-headers)" yes "$([ -n "$blog" ] && ! echo "$blog" | grep -q "$NGINX_IP" && echo yes || echo no)"
nlog="$(dc logs --no-log-prefix --since "$since" nginx 2>/dev/null | grep '/api/auth/me' | tail -1)"
echo "       journal nginx : $nlog"
eq "journal nginx : IP forgee absente" yes "$(echo "$nlog" | grep -qE '6\.6\.6\.6|7\.7\.7\.7|8\.8\.8\.8' && echo no || echo yes)"

echo
echo "Bilan : $pass reussi(s), $failn echec(s)"
[ "$failn" -eq 0 ]
