#!/bin/sh
# Entrypoint da camada Vertra do OpenMausBot.
# A Vertra monta o disco persistente sobre /app, então o código vive em
# /opt/openmausbot e todo o estado (dados, HOME, logins) vive em /app.
set -eu

export HOME="${HOME:-/app/home}"
export OMB_DATA_DIR="${OMB_DATA_DIR:-/app/.openmausbot}"
export GH_CONFIG_DIR="${GH_CONFIG_DIR:-/app/.openmausbot/gh}"
export GIT_CONFIG_GLOBAL="${GIT_CONFIG_GLOBAL:-/app/.openmausbot/gitconfig}"
export OMB_LAN="${OMB_LAN:-1}"
export OMB_PORT="${OMB_PORT:-${PORT:-8799}}"
# OMB_PUBLIC_URL vem das variáveis da app na Vertra
# (ex.: https://openmausbot.sp1.vertraweb.app). Sem ela o link de
# pareamento sai com endereço interno e não serve pro Gabriel.
export OMB_STATIC_DIR="${OMB_STATIC_DIR:-/opt/openmausbot/dist}"
export OMB_DUCKDB_DIR="${OMB_DUCKDB_DIR:-/opt/openmausbot/duckdb}"
export OMB_CLI_PREFIX="${OMB_CLI_PREFIX:-openmausbot}"
export OMB_SERVER_IMAGE="${OMB_SERVER_IMAGE:-1}"
export NODE_ENV="${NODE_ENV:-production}"

mkdir -p "$HOME" "$OMB_DATA_DIR" "$GH_CONFIG_DIR"
chmod 700 "$GH_CONFIG_DIR" 2>/dev/null || true
[ -f "$GIT_CONFIG_GLOBAL" ] || : > "$GIT_CONFIG_GLOBAL"
chmod 600 "$GIT_CONFIG_GLOBAL" 2>/dev/null || true

cd /opt/openmausbot

# Pareamento do primeiro navegador: sem terminal na Vertra, o código
# precisa aparecer nos logs. Espera o health responder e imprime um
# código novo (uso único, 10 min). Depois de parear os navegadores,
# desligar com OMB_PAIR_ON_BOOT=0 nas variáveis da app.
if [ "${OMB_PAIR_ON_BOOT:-1}" != "0" ]; then
  (
    i=0
    while [ "$i" -lt 60 ]; do
      if curl -sf "http://127.0.0.1:${OMB_PORT}/api/health" >/dev/null 2>&1; then
        echo "[vertra] servidor no ar; gerando código de pareamento (válido por 10 min):"
        openmausbot pair 2>&1 || echo "[vertra] openmausbot pair falhou; ver logs acima"
        echo "[vertra] depois de parear, defina OMB_PAIR_ON_BOOT=0 nas variáveis da app"
        exit 0
      fi
      i=$((i + 1))
      sleep 2
    done
    echo "[vertra] health não respondeu em 120s; código de pareamento não gerado"
  ) &
fi

echo "[vertra] iniciando OpenMausBot na porta ${OMB_PORT} (public: ${OMB_PUBLIC_URL:-não definida})"
exec node dist-server/server-launcher.js
