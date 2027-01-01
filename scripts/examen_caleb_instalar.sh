#!/usr/bin/env bash
# Deja una máquina nueva (Ubuntu) lista para el examen de Caleb (docs/EXAMEN_CALEB.md): PostgreSQL andando con el usuario
# «odoo», el Python de Odoo en un entorno aparte y las dependencias del Worker. Se puede repetir: lo que ya está, lo salta.
#
#   scripts/examen_caleb_instalar.sh        (como root; después: scripts/examen_caleb.sh preparar)
#
# Variables: VENV (dónde queda el Python de Odoo; por defecto $HOME/venv-odoo).
# No instala nada de producción ni toca nada en vivo.
set -euo pipefail

ROOT="$(cd "$(dirname "$0")/.." && pwd)"
VENV="${VENV:-$HOME/venv-odoo}"

echo "▶ Odoo (submódulo vendor/odoo)"
[[ -f "$ROOT/vendor/odoo/odoo-bin" ]] || git -C "$ROOT" submodule update --init --depth 1 vendor/odoo

echo "▶ Paquetes del sistema"
if ! command -v pg_ctlcluster >/dev/null || ! command -v pg_config >/dev/null || ! python3 -c 'import venv, ensurepip' 2>/dev/null; then
  apt-get update -qq
  apt-get install -y --no-install-recommends postgresql libldap2-dev libsasl2-dev libpq-dev python3-dev python3-venv \
    build-essential >/dev/null
fi

echo "▶ PostgreSQL"
if ! pg_isready -q -h localhost; then
  version="$(pg_lsclusters -h | awk 'NR==1 {print $1}')"
  pg_ctlcluster "$version" main start || service postgresql start
  for _ in $(seq 1 30); do pg_isready -q -h localhost && break; sleep 1; done
fi
pg_isready -q -h localhost || { echo "✖ PostgreSQL no arrancó." >&2; exit 1; }
if [[ "$(su postgres -c "psql -tAc \"SELECT 1 FROM pg_roles WHERE rolname = 'odoo'\"")" != "1" ]]; then
  # Usuario y clave de una base de prueba local: no es ningún secreto.
  su postgres -c "psql -qc \"CREATE ROLE odoo LOGIN SUPERUSER PASSWORD 'odoo'\""
fi

echo "▶ Python de Odoo en $VENV"
[[ -x "$VENV/bin/python" ]] || python3 -m venv "$VENV"
if ! "$VENV/bin/python" -c 'import psycopg2, lxml, werkzeug, babel, reportlab, freezegun, boto3' 2>/dev/null; then
  boto3="$(grep -E '^boto3==' "$ROOT/docker/requirements-dcasa.txt")"
  "$VENV/bin/pip" install -q -r "$ROOT/vendor/odoo/requirements.txt" "$boto3"
fi

echo "▶ Dependencias del Worker (juan/)"
[[ -d "$ROOT/juan/node_modules/@anthropic-ai/sdk" ]] || (cd "$ROOT/juan" && npm ci --no-audit --no-fund >/dev/null)

echo "✔ Listo. Sigue:  PYTHON=$VENV/bin/python scripts/examen_caleb.sh preparar"
