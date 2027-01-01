#!/usr/bin/env bash
# El examen de Caleb (docs/EXAMEN_CALEB.md): casos de chats reales, sin datos de clientas, contestados por el Caleb de verdad
# (el código del Worker `juan/`), contra un Odoo de verdad en ESTA máquina y con la IA de verdad.
#
#   scripts/examen_caleb.sh preparar            instala la base plantilla (los módulos de producción) y carga los datos
#   scripts/examen_caleb.sh ensayo [casos]      corre los casos con una IA de mentira: comprueba el recorrido, no gasta
#   scripts/examen_caleb.sh correr [casos]      corre el examen con la IA real (CORRIDAS=5 por defecto, en paralelo)
#   scripts/examen_caleb.sh calificar [carpeta] pone la nota de una salida (por defecto, la última): comprobaciones fijas y los
#                                               veredictos escritos a mano en veredictos.json (EXAMEN_REVISOR=ia: un modelo revisor,
#                                               cuesta; EXAMEN_SIN_JUEZ=1: solo las comprobaciones fijas)
#
# No toca nada en vivo ni le escribe a nadie: Odoo es local, el «WhatsApp» es un doble y lo único de afuera es la IA.
#
# Variables: PYTHON, ODOO_DIR, DB_HOST, DB_PORT, DB_USER, DB_PASSWORD, EXAMEN_DATOS (carpeta de trabajo, fuera del repositorio),
#            EXAMEN_FECHA (el «hoy» del examen), EXAMEN_FIXTURE (copia de lo que Caleb ve en vivo; fuera del repositorio), CORRIDAS, EXAMEN_TOPE_USD (por corrida),
#            EXAMEN_SALIDA (dónde quedan los resultados).
# La clave de la IA se lee de la variable de entorno EXAMEN_API_KEY (nunca va en un archivo ni en el chat). Sin ella,
# «correr» no arranca; «ensayo» y «calificar» a mano no la necesitan.
# EXAMEN_SOLO_RAPIDO=1: todo el examen con el modelo económico de Caleb (en vivo, las objeciones y los seguimientos van al otro).
set -euo pipefail

ROOT="$(cd "$(dirname "$0")/.." && pwd)"
PYTHON="${PYTHON:-python3}"
DB_HOST="${DB_HOST:-localhost}"
DB_PORT="${DB_PORT:-5432}"
DB_USER="${DB_USER:-odoo}"
DB_PASSWORD="${DB_PASSWORD:-odoo}"
ODOO_DIR="${ODOO_DIR:-$ROOT/vendor/odoo}"
DATOS="${EXAMEN_DATOS:-$HOME/examen-datos}"
PLANTILLA="examen_plantilla"
CORRIDAS="${CORRIDAS:-5}"
# El «hoy» del examen: miércoles 30 de diciembre de 2026, 10:00 a. m. en Panamá (los chats de los casos son de esos días).
FECHA="${EXAMEN_FECHA:-2026-12-30T15:00:00Z}"
export PGPASSWORD="$DB_PASSWORD"
export EXAMEN_RAIZ="$ROOT"
export EXAMEN_FIXTURE="${EXAMEN_FIXTURE:-$DATOS/fixture}"

[[ -f "$ODOO_DIR/odoo-bin" ]] || { echo "✖ No encuentro Odoo en $ODOO_DIR (git submodule update --init vendor/odoo)." >&2; exit 2; }
pg_isready -q -h "$DB_HOST" -p "$DB_PORT" || { echo "✖ PostgreSQL no responde en $DB_HOST:$DB_PORT." >&2; exit 2; }
mkdir -p "$DATOS"

ADDONS="$ODOO_DIR/addons,$ODOO_DIR/odoo/addons,$ROOT/addons"
ODOO=("$PYTHON" "$ODOO_DIR/odoo-bin")
opciones() { echo "--addons-path=$ADDONS" "--db_host=$DB_HOST" "--db_port=$DB_PORT" "--db_user=$DB_USER" "--db_password=$DB_PASSWORD" "-d" "$1" "--data-dir=$DATOS"; }
puerto_libre() { "$PYTHON" -c 'import socket; s = socket.socket(); s.bind(("127.0.0.1", 0)); print(s.getsockname()[1])'; }
secreto() { "$PYTHON" -c 'import secrets; print(secrets.token_hex(24))'; }

# Los módulos de producción: la misma lista que docker/entrypoint.sh.
MODULOS="$(grep -o 'ODOO_MODULES:-[a-z_,0-9]*' "$ROOT/docker/entrypoint.sh" | head -1 | sed 's/.*:-//')"
[[ -n "$MODULOS" ]] || { echo "✖ No pude leer la lista de módulos de docker/entrypoint.sh." >&2; exit 2; }

# Las claves de esta máquina (administrador, vendedora y los tokens entre Odoo y el Worker): se generan una vez y viven fuera del repositorio.
CLAVES="$DATOS/claves.env"
if [[ ! -f "$CLAVES" ]]; then
  umask 077
  {
    echo "INTEGRACION_CLAVE_ADMIN=$(secreto)"
    echo "INTEGRACION_CLAVE_VENDEDORA=$(secreto)"
    echo "JUAN_ODOO_TOKEN=$(secreto)"
    echo "JUAN_WORKER_TOKEN=$(secreto)"
    echo "DCASA_PIN_PEPPER=$(secreto)"
  } >"$CLAVES"
fi
set -a
# shellcheck disable=SC1090
source "$CLAVES"
set +a

cargar_datos() {
  # shellcheck disable=SC2046
  "${ODOO[@]}" shell $(opciones "$PLANTILLA") --http-port="$(puerto_libre)" --max-cron-threads=0 --logfile="$DATOS/datos.log" \
    <"$ROOT/scripts/examen_caleb_datos.py" >"$DATOS/datos.out" 2>&1 || { echo "✖ Fallaron los datos:" >&2; tail -n 30 "$DATOS/datos.out" >&2; exit 1; }
  grep -v '^$' "$DATOS/datos.out" | tail -n 12
}

preparar() {
  if [[ "$(psql -tAq -h "$DB_HOST" -p "$DB_PORT" -U "$DB_USER" -d postgres -c "SELECT 1 FROM pg_database WHERE datname = '$PLANTILLA'")" != "1" || "${REINSTALAR:-0}" == "1" ]]; then
    dropdb --if-exists -h "$DB_HOST" -p "$DB_PORT" -U "$DB_USER" "$PLANTILLA"
    echo "▶ Instalando los módulos de producción en $PLANTILLA (unos minutos)"
    # shellcheck disable=SC2046
    "${ODOO[@]}" $(opciones "$PLANTILLA") -i "$MODULOS" --without-demo=all --load-language=es_PA --stop-after-init --max-cron-threads=0 \
      --logfile="$DATOS/instalar.log" || { tail -n 40 "$DATOS/instalar.log" >&2; exit 1; }
    if grep -qE ' (ERROR|CRITICAL) ' "$DATOS/instalar.log"; then grep -E ' (ERROR|CRITICAL) ' "$DATOS/instalar.log" | head -20 >&2; exit 1; fi
  fi
  echo "▶ Cargando los datos del examen"
  cargar_datos
}

PIDS=()
BASES=()
limpiar() {
  local rc=$?
  set +e
  for pid in "${PIDS[@]:-}"; do [[ -n "$pid" ]] && kill "$pid" 2>/dev/null; done
  sleep 1
  for pid in "${PIDS[@]:-}"; do [[ -n "$pid" ]] && kill -9 "$pid" 2>/dev/null; done
  if [[ "${CONSERVAR:-0}" != "1" ]]; then
    for b in "${BASES[@]:-}"; do
      [[ -n "$b" ]] || continue
      dropdb --if-exists -h "$DB_HOST" -p "$DB_PORT" -U "$DB_USER" "$b" >/dev/null 2>&1
      rm -rf "$DATOS/filestore/$b"
    done
  fi
  exit "$rc"
}

# Levanta el Odoo de una corrida (su propia copia de la base plantilla) y deja su puerto en PUERTOS_ODOO[n].
declare -A PUERTOS_ODOO PUERTOS_JUAN NOMBRES
levantar_odoo() {
  local n="$1" base="examen_c$1_$$" pid
  PUERTOS_ODOO[$n]="$(puerto_libre)"
  PUERTOS_JUAN[$n]="$(puerto_libre)"
  NOMBRES[$n]="$base"
  BASES+=("$base")
  dropdb --if-exists -h "$DB_HOST" -p "$DB_PORT" -U "$DB_USER" "$base" 2>/dev/null
  createdb -h "$DB_HOST" -p "$DB_PORT" -U "$DB_USER" -T "$PLANTILLA" "$base"
  rm -rf "$DATOS/filestore/$base"
  if [[ -d "$DATOS/filestore/$PLANTILLA" ]]; then cp -r "$DATOS/filestore/$PLANTILLA" "$DATOS/filestore/$base"; fi
  # shellcheck disable=SC2046
  JUAN_URL="http://127.0.0.1:${PUERTOS_JUAN[$n]}" "$PYTHON" "$ROOT/scripts/examen_caleb_reloj.py" "$ODOO_DIR/odoo-bin" $(opciones "$base") --workers=0 --max-cron-threads=0 --http-interface=127.0.0.1 \
    --http-port="${PUERTOS_ODOO[$n]}" --db-filter="^${base}\$" --logfile="$SALIDA/odoo_c$n.log" >/dev/null 2>&1 &
  pid=$!
  PIDS+=("$pid")
  for _ in $(seq 1 180); do
    curl -fsS "http://127.0.0.1:${PUERTOS_ODOO[$n]}/web/health" >/dev/null 2>&1 && return 0
    kill -0 "$pid" 2>/dev/null || { echo "✖ El Odoo de la corrida $n se cerró al arrancar." >&2; tail -n 20 "$SALIDA/odoo_c$n.log" >&2; return 1; }
    sleep 1
  done
  echo "✖ El Odoo de la corrida $n no arrancó a tiempo." >&2
  return 1
}

examinar() {
  local n="$1" modo="$2" casos="$3"
  cd "$ROOT/juan"
  # La IA real sale por el proxy del entorno: Node tiene que leer HTTPS_PROXY, y la API no puede estar en NO_PROXY.
  NODE_USE_ENV_PROXY=1 NO_PROXY="localhost,127.0.0.1,::1" no_proxy="localhost,127.0.0.1,::1" \
  ODOO_INTEGRACION_URL="http://127.0.0.1:${PUERTOS_ODOO[$n]}" ODOO_INTEGRACION_DB="${NOMBRES[$n]}" JUAN_INTEGRACION_PUERTO="${PUERTOS_JUAN[$n]}" \
  EXAMEN_CORRIDA="$n" EXAMEN_MODO="$modo" EXAMEN_CASOS="$casos" EXAMEN_SALIDA="$SALIDA" \
  npx vitest run --config vitest.examen.config.ts >"$SALIDA/corrida_c$n.log" 2>&1
}

correr() {
  local modo="$1" casos="${2:-}"
  SALIDA="${EXAMEN_SALIDA:-$DATOS/salida/$(date +%Y%m%d-%H%M%S)-$modo}"
  mkdir -p "$SALIDA"
  trap limpiar EXIT
  trap 'exit 130' INT TERM
  # El examen corre siempre «el mismo día»: así la nota de hoy y la del mes que viene se pueden comparar.
  EXAMEN_DESFASE_MS="$("$PYTHON" -c 'import sys, datetime as d; f = d.datetime.fromisoformat(sys.argv[1].replace("Z", "+00:00")); print(int((f - d.datetime.now(d.timezone.utc)).total_seconds() * 1000))' "$FECHA")"
  export EXAMEN_DESFASE_MS
  echo "▶ Examen ($modo): $CORRIDAS corrida(s) · fecha del examen $FECHA · resultados en $SALIDA"
  for n in $(seq 1 "$CORRIDAS"); do levantar_odoo "$n"; done
  local esperar=() rc=0
  for n in $(seq 1 "$CORRIDAS"); do
    examinar "$n" "$modo" "$casos" &
    esperar+=($!)
    sleep 1
  done
  for p in "${esperar[@]}"; do wait "$p" || rc=1; done
  grep -h "^\[examen" "$SALIDA"/corrida_c*.log 2>/dev/null | tail -n 400 || true
  if [[ $rc -ne 0 ]]; then echo "✖ Alguna corrida falló: mira $SALIDA/corrida_c*.log" >&2; fi
  echo "$SALIDA" >"$DATOS/ultima_salida.txt"
  return $rc
}

calificar() {
  local carpeta="${1:-$(cat "$DATOS/ultima_salida.txt" 2>/dev/null || true)}"
  [[ -d "$carpeta" ]] || { echo "✖ No hay una salida que calificar (corre antes «correr» o «ensayo»)." >&2; exit 2; }
  # La IA sale por el proxy del entorno; lo local, directo.
  if [[ "${EXAMEN_REVISOR:-mano}" == "ia" && -z "${EXAMEN_SIN_JUEZ:-}" && -z "${EXAMEN_API_KEY:-}" ]]; then
    echo "✖ Falta la clave de la IA (variable de entorno EXAMEN_API_KEY) para el revisor de IA." >&2
    exit 2
  fi
  (cd "$ROOT/juan" && NODE_USE_ENV_PROXY=1 NO_PROXY="localhost,127.0.0.1,::1${NO_PROXY:+,$NO_PROXY}" no_proxy="localhost,127.0.0.1,::1${no_proxy:+,$no_proxy}" \
    node examen/calificar.mjs "$carpeta")
}

case "${1:-}" in
  preparar) preparar ;;
  calificar) calificar "${2:-}" ;;
  ensayo) CORRIDAS="${CORRIDAS_ENSAYO:-1}"; correr ensayo "${2:-}" ;;
  correr)
    [[ -n "${EXAMEN_API_KEY:-}" ]] || { echo "✖ Falta la clave de la IA (variable de entorno EXAMEN_API_KEY)." >&2; exit 2; }
    correr real "${2:-}" ;;
  *) sed -n '2,14p' "$0"; exit 2 ;;
esac
