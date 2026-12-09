#!/usr/bin/env bash
# Certificats de TEST pour nginx (jetables, ignores par git : certs/ et *.crt/*.key).
#
#   deploy/nginx/gen-certs.sh [repertoire-de-sortie]     (defaut : deploy/nginx/certs)
#   FORCE=1 deploy/nginx/gen-certs.sh                    regenere meme si deja present
#
# Reutilise scripts/generate_test_certs.sh (non modifie) : l'AC locale et le certificat
# "backend" (SAN localhost et 127.0.0.1, serverAuth) deviennent la CA et le certificat serveur
# de nginx (server.crt / server.key). Le certificat client DAB est supprime (mTLS non
# implemente) et la cle de l'AC aussi (plus necessaire apres emission).
set -euo pipefail

here="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
root="$(cd "$here/../.." && pwd)"
out="${1:-$here/certs}"

if [ -e "$out/server.crt" ] && [ "${FORCE:-0}" != "1" ]; then
  echo "$out/server.crt existe deja (FORCE=1 pour regenerer)."
  exit 0
fi

rm -rf "$out"
bash "$root/scripts/generate_test_certs.sh" "$out" >/dev/null   # bash : le script existant n'est pas executable
mv "$out/backend.crt" "$out/server.crt"
mv "$out/backend.key" "$out/server.key"
rm -f "$out/atm.crt" "$out/atm.key" "$out/ca.key"
chmod 644 "$out/ca.crt" "$out/server.crt"
chmod 600 "$out/server.key"

openssl verify -CAfile "$out/ca.crt" -purpose sslserver "$out/server.crt"
san="$(openssl x509 -in "$out/server.crt" -noout -ext subjectAltName)"
echo "$san"
case "$san" in
  *DNS:localhost*IP*127.0.0.1*) ;;
  *) echo "SAN attendu : DNS:localhost et IP:127.0.0.1" >&2; exit 1 ;;
esac
echo "Certificats ecrits dans $out : ca.crt (a faire approuver au client), server.crt, server.key"
echo "Certificats de test : ne jamais les utiliser hors d'un essai local."
