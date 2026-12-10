#!/usr/bin/env bash
# Certificats de TEST pour le listener mTLS (8443) de nginx (R-023 / R-134). Jetables, ignores par git.
#
#   deploy/nginx/gen-mtls-certs.sh [repertoire-serveur [repertoire-client]]
#     defaut : deploy/nginx/certs  et  deploy/nginx/certs-client
#
# Cree, sans jamais ecraser un fichier existant (idempotent) :
#   FORCE=1 : supprime puis regenere ces 6 fichiers (et eux seuls).
#   <serveur>/client-ca.crt     AC client de test : seule partie montee dans nginx
#   <client>/client.crt/.key    certificat client valide (clientAuth), signe par cette AC
#   <client>/wrong-ca.crt       AUTRE AC, inconnue de nginx (tests negatifs)
#   <client>/wrong-client.crt/.key   certificat client signe par l'AUTRE AC
# Les cles des AC sont supprimees apres emission. Le certificat serveur (server.crt) est celui de
# gen-certs.sh, reutilise tel quel. Cles en mode 600. TEST SEULEMENT : un vrai parc de DAB exige
# une PKI de production (voir README.md).
set -euo pipefail

here="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
srv="${1:-$here/certs}"
cli="${2:-$here/certs-client}"
DAYS="${DAYS:-365}"
command -v openssl >/dev/null || { echo "openssl requis" >&2; exit 1; }
[ -n "${MSYSTEM:-}" ] && export MSYS2_ARG_CONV_EXCL='*'

if [ "${FORCE:-0}" = "1" ]; then   # regeneration explicite : seuls les 6 fichiers mTLS de test sont supprimes
  rm -f "$srv/client-ca.crt" "$cli/client.crt" "$cli/client.key" "$cli/wrong-client.crt" "$cli/wrong-client.key" "$cli/wrong-ca.crt"
fi

if [ -e "$srv/client-ca.crt" ] && [ -e "$cli/client.crt" ] && [ -e "$cli/client.key" ] \
   && [ -e "$cli/wrong-client.crt" ] && [ -e "$cli/wrong-client.key" ] && [ -e "$cli/wrong-ca.crt" ]; then
  echo "Certificats mTLS de test deja presents ($srv/client-ca.crt, $cli) : rien a faire."
  exit 0
fi
for f in "$srv/client-ca.crt" "$cli/client.crt" "$cli/client.key" "$cli/wrong-client.crt" "$cli/wrong-client.key" "$cli/wrong-ca.crt"; do
  if [ -e "$f" ]; then
    echo "$f existe deja mais l'ensemble est incomplet : supprimer les fichiers mTLS de test puis relancer (rien n'est ecrase)." >&2
    exit 1
  fi
done

umask 077
mkdir -p "$srv" "$cli"
w="$(mktemp -d)"; trap 'rm -rf "$w"' EXIT

mkca() {  # nom, CN
  openssl genrsa -out "$w/$1.key" 3072 2>/dev/null
  openssl req -x509 -new -nodes -key "$w/$1.key" -sha256 -days "$DAYS" -subj "/CN=$2" \
    -addext "basicConstraints=critical,CA:TRUE" -addext "keyUsage=critical,keyCertSign,cRLSign" -out "$w/$1.crt"
}
mkclient() {  # AC, nom, CN
  openssl genrsa -out "$w/$2.key" 2048 2>/dev/null
  openssl req -new -key "$w/$2.key" -subj "/CN=$3" -out "$w/$2.csr"
  printf 'basicConstraints=CA:FALSE\nkeyUsage=digitalSignature\nextendedKeyUsage=clientAuth\n' > "$w/$2.ext"
  openssl x509 -req -in "$w/$2.csr" -CA "$w/$1.crt" -CAkey "$w/$1.key" -CAcreateserial \
    -days "$DAYS" -sha256 -extfile "$w/$2.ext" -out "$w/$2.crt" 2>/dev/null
}

mkca client-ca "ATM Test Client CA (TEST ONLY)"
mkca wrong-ca "ATM Wrong CA (TEST ONLY)"
mkclient client-ca client "atm-demo-01"
mkclient wrong-ca wrong-client "atm-demo-01"

openssl verify -CAfile "$w/client-ca.crt" -purpose sslclient "$w/client.crt" >/dev/null
if openssl verify -CAfile "$w/client-ca.crt" "$w/wrong-client.crt" >/dev/null 2>&1; then
  echo "le certificat de la mauvaise AC ne doit pas etre valide pour client-ca" >&2; exit 1
fi

install -m 644 "$w/client-ca.crt" "$srv/client-ca.crt"
install -m 644 "$w/client.crt" "$cli/client.crt"
install -m 600 "$w/client.key" "$cli/client.key"
install -m 644 "$w/wrong-ca.crt" "$cli/wrong-ca.crt"
install -m 644 "$w/wrong-client.crt" "$cli/wrong-client.crt"
install -m 600 "$w/wrong-client.key" "$cli/wrong-client.key"
echo "AC client de test : $srv/client-ca.crt ; certificats clients de test : $cli (client, wrong-client)."
echo "Certificats de test : ne jamais les utiliser hors d'un essai local."
