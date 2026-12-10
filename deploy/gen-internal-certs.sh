#!/usr/bin/env bash
# Certificats de TEST du TLS interne (R-101 / S-052) : nginx -> signer, nginx -> backend,
# signer -> backend, backend/migrate -> PostgreSQL. Jetables, ignores par git.
#
#   deploy/gen-internal-certs.sh [repertoire-de-sortie]     (defaut : deploy/internal-certs)
#
# Cree une AC de test (ca.crt) et un certificat serveur par service, avec pour SAN le NOM DE
# SERVICE Compose (db, backend, atm-signer) : les clients verifient donc le nom (verify-full).
#   <sortie>/ca.crt                    AC interne (publique) ; approuvee par nginx, signer, backend
#   <sortie>/db/server.{crt,key}       PostgreSQL        SAN db, localhost
#   <sortie>/backend/server.{crt,key}  backend FastAPI   SAN backend, localhost, 127.0.0.1
#   <sortie>/atm-signer/server.{crt,key}  signer         SAN atm-signer, localhost, 127.0.0.1
# Cles privees en mode 600. La cle de l'AC est creee dans un repertoire temporaire et DETRUITE
# des l'emission : elle n'est jamais ecrite dans le depot. Consequence : l'AC n'emet plus rien
# apres coup ; pour renouveler, supprimer le repertoire de sortie puis relancer le script.
#
# Idempotent : si tout est deja present, ne fait rien ; n'ecrase JAMAIS un fichier existant
# (un etat partiel est une erreur explicite). Aucun secret n'est affiche. Les certificats de
# test ne doivent jamais servir hors d'un essai local. docker-compose.yml monte ce repertoire
# en lecture seule (service tls-init) ; il est ignore par git (.gitignore).
set -euo pipefail

here="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
out="${1:-$here/internal-certs}"
days="${DAYS:-365}"
services="db backend atm-signer"

command -v openssl >/dev/null 2>&1 || { echo "openssl est requis" >&2; exit 1; }
if [ -n "${MSYSTEM:-}" ]; then export MSYS2_ARG_CONV_EXCL='*'; fi

expected=("$out/ca.crt")
for s in $services; do expected+=("$out/$s/server.crt" "$out/$s/server.key"); done
present=0
for f in "${expected[@]}"; do [ -e "$f" ] && present=$((present+1)); done
if [ "$present" -eq "${#expected[@]}" ]; then
  echo "$out : certificats internes deja presents, rien n'est ecrase."
  exit 0
fi
if [ "$present" -ne 0 ]; then
  echo "$out : etat partiel ($present/${#expected[@]} fichiers). Rien n'est ecrase : supprimer ce repertoire puis relancer." >&2
  exit 1
fi

umask 077
work="$(mktemp -d)"
trap 'rm -rf "$work"' EXIT          # detruit aussi ca.key

san_for() {
  case "$1" in
    db) echo "DNS:db,DNS:localhost" ;;
    backend) echo "DNS:backend,DNS:localhost,IP:127.0.0.1" ;;
    atm-signer) echo "DNS:atm-signer,DNS:localhost,IP:127.0.0.1" ;;
  esac
}

cd "$work"
openssl ecparam -name prime256v1 -genkey -noout -out ca.key
printf 'basicConstraints=critical,CA:TRUE,pathlen:0\nkeyUsage=critical,keyCertSign,cRLSign\nsubjectKeyIdentifier=hash\n' > ca.ext
openssl req -new -key ca.key -subj "/O=ATM demo (TEST)/CN=ATM demo internal test CA" -out ca.csr
openssl x509 -req -in ca.csr -signkey ca.key -days "$days" -sha256 -extfile ca.ext -out ca.crt 2>/dev/null

for s in $services; do
  mkdir "$s"
  openssl ecparam -name prime256v1 -genkey -noout -out "$s/server.key"
  openssl req -new -key "$s/server.key" -subj "/O=ATM demo (TEST)/CN=$s" -out "$s.csr"
  printf 'basicConstraints=critical,CA:FALSE\nkeyUsage=critical,digitalSignature\nextendedKeyUsage=serverAuth\nsubjectAltName=%s\nsubjectKeyIdentifier=hash\nauthorityKeyIdentifier=keyid\n' \
    "$(san_for "$s")" > "$s.ext"
  openssl x509 -req -in "$s.csr" -CA ca.crt -CAkey ca.key -CAcreateserial -days "$days" -sha256 \
    -extfile "$s.ext" -out "$s/server.crt" 2>/dev/null
  openssl verify -CAfile ca.crt -purpose sslserver "$s/server.crt" >/dev/null
done

mkdir -p "$out"
for s in $services; do mkdir -p "$out/$s"; done
install -m 644 ca.crt "$out/ca.crt"
for s in $services; do
  install -m 644 "$s/server.crt" "$out/$s/server.crt"
  install -m 600 "$s/server.key" "$out/$s/server.key"
done
chmod 755 "$out" "$out"/*/ 2>/dev/null || true
echo "Certificats internes de TEST ecrits dans $out (cles 600, cle de l'AC detruite) :"
for s in $services; do
  echo "  $s : $(openssl x509 -in "$out/$s/server.crt" -noout -ext subjectAltName | tail -1 | sed 's/^ *//')"
done
