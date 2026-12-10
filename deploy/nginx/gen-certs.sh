#!/usr/bin/env bash
# Certificats de TEST pour nginx (jetables, ignores par git : certs/ et *.crt/*.key).
#
#   deploy/nginx/gen-certs.sh [repertoire-de-sortie]     (defaut : deploy/nginx/certs)
#   FORCE=1 deploy/nginx/gen-certs.sh                    regenere meme si deja present
#
# Reutilise scripts/generate_test_certs.sh : l'AC locale et le certificat
# "backend" (SAN localhost et 127.0.0.1, serverAuth) deviennent la CA et le certificat serveur
# de nginx (server.crt / server.key). Le certificat client DAB est supprime (mTLS non
# utilise) et la cle de l'AC aussi (plus necessaire apres emission).
# Appelle aussi deploy/gen-internal-certs.sh (TLS interne, AC distincte de celle-ci).
set -euo pipefail

here="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
root="$(cd "$here/../.." && pwd)"
out="${1:-$here/certs}"

# TLS interne (nginx -> signer/backend, signer -> backend, backend -> PostgreSQL) : AC de test et
# certificats par service dans deploy/internal-certs. Idempotent, n'ecrase rien (FORCE sans effet).
bash "$here/../gen-internal-certs.sh"

if [ -e "$out/server.crt" ] && [ "${FORCE:-0}" != "1" ]; then
  echo "$out/server.crt existe deja (FORCE=1 pour regenerer)."
  bash "$here/gen-mtls-certs.sh" "$out"   # certificats mTLS (8443) : idempotent, n'ecrase rien
  exit 0
fi

rm -rf "$out"
bash "$root/scripts/generate_test_certs.sh" "$out" >/dev/null   # appel par bash : ne depend pas du bit executable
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
bash "$here/gen-mtls-certs.sh" "$out"   # AC client et certificats clients de test du listener mTLS (8443)
