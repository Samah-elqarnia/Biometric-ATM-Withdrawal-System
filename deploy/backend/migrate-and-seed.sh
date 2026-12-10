#!/bin/sh
# Service d'initialisation (docker-compose : `migrate`). Un seul passage, puis le conteneur s'arrete.
#   1. alembic upgrade head (migrations 0001 a 0004 ; jamais create_all) : idempotent.
#   2. seed backend/seed.py selon SEED_MODE :
#        first  (defaut) : seulement si le DAB fictif DEMO-ATM n'existe pas encore (premier demarrage) ;
#        always          : toujours (ATTENTION : le seed remet TOUS les comptes DEMO-* a 5000.00 DH
#                          et leur plafond a 2000.00 DH, y compris ceux crees par enrolement) ;
#        never           : jamais.
#   Re-semer a la demande : docker compose run --rm -e SEED_MODE=always migrate
set -eu
cd /app

echo "migrate: alembic upgrade head"
alembic -c backend/alembic.ini upgrade head

mode="${SEED_MODE:-first}"
case "$mode" in
  first|always|never) ;;
  *) echo "migrate: SEED_MODE doit valoir first, always ou never (recu : $mode)" >&2; exit 1 ;;
esac

if [ "$mode" = "never" ]; then
  echo "migrate: seed ignore (SEED_MODE=never)"
  exit 0
fi

if [ "$mode" = "first" ]; then
  rc=0
  python - <<'PY' || rc=$?
import os, sys
from sqlalchemy import select
from backend.app.database.connection import SessionLocal
from backend.app.models import AtmDevice

with SessionLocal() as db:
    atm = db.scalar(select(AtmDevice).where(AtmDevice.name == "DEMO-ATM"))
if atm is None:
    sys.exit(10)
expected = os.getenv("SEED_ATM_ID", "").strip()
if expected and atm.id != expected:
    print("migrate: le DAB fictif existant a un autre identifiant que SEED_ATM_ID.", file=sys.stderr)
    print("migrate: .env a ete regenere ? Reinitialiser : docker compose down -v (efface les donnees).", file=sys.stderr)
    sys.exit(11)
sys.exit(0)
PY
  case "$rc" in
    0) echo "migrate: donnees fictives deja presentes, seed ignore (SEED_MODE=first)"; exit 0 ;;
    10) echo "migrate: premier demarrage, execution du seed" ;;
    *) echo "migrate: verification du premier demarrage en echec (code $rc)" >&2; exit 1 ;;
  esac
fi

python -m backend.seed
