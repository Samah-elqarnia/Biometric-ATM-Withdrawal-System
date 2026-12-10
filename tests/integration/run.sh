#!/usr/bin/env bash
# Lance les tests d'integration LOT 5 contre la pile Compose DEJA demarree (projet atmdemo).
#   tests/integration/run.sh            toute la suite
#   tests/integration/run.sh -k test_b  options pytest supplementaires
# Code de retour : 0 si aucun echec (les elements « non executes » sont listes), sinon != 0.
set -uo pipefail
ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)"
cd "$ROOT" || exit 2
[ -r .env ] || { echo ".env absent : deploy/gen-env.sh puis docker compose up -d --build" >&2; exit 2; }
[ -r deploy/nginx/certs/ca.crt ] || { echo "ca.crt absent : deploy/nginx/gen-certs.sh" >&2; exit 2; }
PY="${PYTHON:-$ROOT/.venv/bin/python}"
[ -x "$PY" ] || PY=python3
export PYTHONDONTWRITEBYTECODE=1 PYTHONPATH="$ROOT"
exec "$PY" -W ignore::UserWarning -m pytest -p no:cacheprovider tests/integration -q "$@"
