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
# (ex.: https://openmausbot.sp1.vertraweb.app).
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

# Login single-user via variáveis da app (e-mail + hash scrypt da
# senha). Pareamento foi removido: sem fallback, faltou variável o
# boot para aqui em vez de subir app pública sem login ou trancada
# sem explicação. Definir as variáveis ANTES de atualizar a imagem.
if [ -z "${OMB_OWNER_EMAIL:-}" ] || [ -z "${OMB_OWNER_PASSWORD_HASH:-}" ]; then
  echo "[vertra] ERRO: OMB_OWNER_EMAIL e OMB_OWNER_PASSWORD_HASH são obrigatórias" >&2
  echo "[vertra] defina nas variáveis da app (gerar hash: vertra/README.md) e reinicie" >&2
  exit 1
fi
case "$OMB_OWNER_PASSWORD_HASH" in
  scrypt\$*) ;;
  *) echo "[vertra] ERRO: OMB_OWNER_PASSWORD_HASH fora do formato scrypt\$N\$r\$p\$salt\$hash" >&2; exit 1 ;;
esac

# Carimbo do build nos logs: prova qual imagem está no ar sem depender
# do painel (versão errada rodando já aconteceu; stamp some = não é a nossa).
echo "[vertra] build-stamp: $(cat /opt/openmausbot/dist/build-stamp.json 2>/dev/null || echo AUSENTE)"
echo "[vertra] iniciando OpenMausBot na porta ${OMB_PORT} (public: ${OMB_PUBLIC_URL:-não definida})"
exec node dist-server/server-launcher.js
