#!/usr/bin/env bash
# Disposable TLS material for the local demonstration (nginx TLS).
#
#   ./scripts/generate_test_certs.sh [output-dir]
#
# Produces a local CA, a server certificate and an ATM client certificate.
# The client certificate is not used: mTLS is not implemented, the ATM
# authenticates with HMAC request signatures. The output directory is gitignored and must never be used
# outside local tests: these keys are not secrets worth protecting, they are
# public demo material.
set -euo pipefail

OUT="${1:-certs}"
DAYS="${DAYS:-365}"

if ! command -v openssl >/dev/null 2>&1; then
  echo "openssl is required" >&2
  exit 1
fi

# Git Bash would rewrite /CN=... as a Windows path; keep OpenSSL arguments verbatim.
if [ -n "${MSYSTEM:-}" ]; then
  export MSYS2_ARG_CONV_EXCL='*'
fi

umask 077
mkdir -p "$OUT"
cd "$OUT"

openssl genrsa -out ca.key 4096 2>/dev/null
openssl req -x509 -new -nodes -key ca.key -sha256 -days "$DAYS" \
  -subj "/CN=Biometric ATM Demo CA" -out ca.crt

issue() {
  local name="$1" cn="$2" san="$3" usage="$4"
  openssl genrsa -out "$name.key" 2048 2>/dev/null
  openssl req -new -key "$name.key" -subj "/CN=$cn" -out "$name.csr"
  printf "subjectAltName=%s\nextendedKeyUsage=%s\nkeyUsage=digitalSignature,keyEncipherment\n" \
    "$san" "$usage" > "$name.ext"
  openssl x509 -req -in "$name.csr" -CA ca.crt -CAkey ca.key -CAcreateserial \
    -days "$DAYS" -sha256 -extfile "$name.ext" -out "$name.crt" 2>/dev/null
  rm -f "$name.csr" "$name.ext"
}

issue backend "backend.local" "DNS:backend.local,DNS:localhost,IP:127.0.0.1" "serverAuth"
issue atm "atm-demo-01" "DNS:atm-demo-01" "clientAuth"

chmod 600 ./*.key
rm -f ca.srl

echo "Certificates written to $OUT/ (gitignored):"
echo "  ca.crt            local certificate authority"
echo "  backend.crt/.key  server certificate (serverAuth)"
echo "  atm.crt/.key      ATM client certificate (clientAuth)"
echo "Never reuse these certificates outside local tests."
