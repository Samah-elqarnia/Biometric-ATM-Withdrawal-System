#!/usr/bin/env bash
# Genere un fichier .env de TEST pour docker-compose.yml : secrets aleatoires locaux, jetables.
#
#   deploy/gen-env.sh                          cree .env a la racine du depot (refuse d'ecraser)
#   deploy/gen-env.sh --force                  remplace un .env existant (tous les secrets changent :
#                                              reinitialiser aussi la base : docker compose down -v)
#   deploy/gen-env.sh --show-demo-credentials  affiche les identifiants FICTIFS du personnel
#   deploy/gen-env.sh --output chemin          autre fichier de sortie
#
# Les secrets ne sont jamais affiches (seul le mot de passe fictif du personnel, sur demande).
# Le fichier est cree en mode 600 ; .env est ignore par git. Apres creation, appelle
# deploy/gen-internal-certs.sh (certificats du TLS interne, idempotent). Avec un .env deja
# present, le script refuse et ne touche a rien : lancer alors deploy/gen-internal-certs.sh seul.
set -euo pipefail

here="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
root="$(cd "$here/.." && pwd)"
out="$root/.env"
force=0
show=0
while [ $# -gt 0 ]; do
  case "$1" in
    --force) force=1 ;;
    --show-demo-credentials) show=1 ;;
    --output) shift; out="${1:?--output demande un chemin}" ;;
    -h|--help) sed -n '2,12p' "$0"; exit 0 ;;
    *) echo "option inconnue : $1" >&2; exit 2 ;;
  esac
  shift
done

command -v openssl >/dev/null 2>&1 || { echo "openssl est requis" >&2; exit 1; }

if [ -e "$out" ] && [ "$force" != 1 ]; then
  echo "$out existe deja : il n'est pas ecrase (utiliser --force pour le remplacer)." >&2
  exit 1
fi

urlsafe() {  # $1 = nombre d'octets aleatoires ; sortie : base64 URL-safe sans padding
  openssl rand -base64 "$1" | tr '+/' '-_' | tr -d '=\n'
}
if [ -r /proc/sys/kernel/random/uuid ]; then
  atm_id="$(cat /proc/sys/kernel/random/uuid)"
else
  atm_id="$(python3 -c 'import uuid;print(uuid.uuid4())')"
fi

jwt_secret="$(urlsafe 48)"
audit_key="$(urlsafe 48)"
atm_secret="$(urlsafe 48)"
template_key="$(openssl rand -base64 32 | tr -d '\n')"       # base64 standard de 32 octets (security/config.py)
pg_password="$(openssl rand -hex 24)"                         # hex : sans caractere special dans l'URL
staff_password="$(urlsafe 15)"                                # 20 caracteres (>= 12 exige par le seed)

[ "${#atm_secret}" -ge 32 ] && [ "${#jwt_secret}" -ge 32 ] && [ "${#audit_key}" -ge 32 ] || {
  echo "secret trop court (openssl rand a echoue ?)" >&2; exit 1; }

umask 077
tmp="$(mktemp "$(dirname "$out")/.env.XXXXXX")"
trap 'rm -f "$tmp"' EXIT
cat > "$tmp" <<ENV
# Genere par deploy/gen-env.sh : secrets de TEST, locaux, jetables. NE JAMAIS COMMITER.
# Les valeurs ne servent qu'a la demonstration (donnees fictives).

# --- Reseau public (seul nginx est publie) -------------------------------
PUBLIC_HOST=localhost
PUBLIC_HTTPS_PORT=8443
PUBLIC_HTTP_PORT=8081
BIND_ADDR=127.0.0.1

# --- PostgreSQL (non publie, reseau db-net) --------------------------------
POSTGRES_USER=atm
POSTGRES_DB=atm
POSTGRES_PASSWORD=$pg_password

# --- Backend ----------------------------------------------------------------
JWT_SECRET=$jwt_secret
AUDIT_HMAC_KEY=$audit_key
TEMPLATE_ENCRYPTION_KEYS='{"v1": "$template_key"}'
TEMPLATE_KEY_VERSION=v1
TOTP_THRESHOLD_DH=1000
DEMO_INITIAL_BALANCE=5000.00
ENABLE_EVALUATION_METRICS=0

# --- DAB simule : ATM_ID = cle de ATM_KEYS = SEED_ATM_ID, meme secret -------
ATM_ID=$atm_id
ATM_SECRET=$atm_secret
ATM_KEYS='{"$atm_id": "$atm_secret"}'

# --- Initialisation (service migrate) ---------------------------------------
SEED_STAFF_PASSWORD=$staff_password
SEED_MODE=first
ENV
chmod 600 "$tmp"
mv -f "$tmp" "$out"
trap - EXIT
chmod 600 "$out"
echo "$out cree (mode 600). Secrets non affiches."
# TLS interne (R-101) : docker-compose.yml monte deploy/internal-certs. Idempotent, n'ecrase rien.
bash "$here/gen-internal-certs.sh"
if [ "$show" = 1 ]; then
  echo "Identifiants FICTIFS de demonstration du personnel (un meme mot de passe de test) :"
  echo "  comptes : agent1, supervisor1, auditor1, admin1"
  echo "  mot de passe : $staff_password"
fi
