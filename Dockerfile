# Dockerfile da imagem Vertra do OpenMausBot.
#
# Build na Vertra Cloud a partir deste repositorio (vinculado em
# Dashboard -> Imagens Docker -> OpenMausBot -> GitHub). A imagem base e a do
# fork Personed/OpenMausBot publicada no GHCR pelo workflow "Docker image"
# (docker.yml do upstream) a cada push/PR mergeado na main:
#
#   ghcr.io/personed/openmausbot:sha-<commit>
#
# O workflow sync-image (.github/workflows/sync-image.yml) atualiza a linha
# FROM abaixo quando uma imagem nova aparece no GHCR; o push resultante
# reconstroi esta imagem na Vertra e, com "Atualizar os apps automaticamente
# apos cada build" ligado, reinicia o app OpenMausBot na versao nova.
#
# Nada compila do fonte no builder da Vertra (4 GB RAM, 26 min): o build
# pesado acontece no GitHub Actions e aqui so se acrescenta a camada que a
# Vertra precisa (engines, ferramentas, codigo em /opt/openmausbot, patch do
# SubQ e entrypoint).
FROM ghcr.io/personed/openmausbot:sha-1fc126329dba889947c1113e6f77d5b25dd372a1

USER root

# python3, ffmpeg e utilidades que o target cloud-home traz e o server não.
RUN apt-get update \
  && apt-get install -y --no-install-recommends python3 python3-venv ffmpeg poppler-utils \
  && rm -rf /var/lib/apt/lists/* \
  && python3 --version && ffmpeg -version | head -1

# Engines Claude Code + Codex e pnpm, pinados. Sem isso os bots nascem
# sem cérebro e o primeiro boot vira gambiarra (lição do OpenClaw pelado).
# A prova de que iniciam roda no build: engine que não sobe quebra aqui,
# não na tela do Gabriel.
RUN HOME=/tmp/omb-build-home npm install -g --no-audit --no-fund \
      @anthropic-ai/claude-code@2.1.358 \
      @openai/codex@0.180.0 \
      pnpm@10.33.0 \
  && HOME=/tmp/omb-build-home claude --version \
  && HOME=/tmp/omb-build-home codex --version \
  && HOME=/tmp/omb-build-home pnpm --version \
  && rm -rf /tmp/omb-build-home /tmp/npm-cache /tmp/node-compile-cache

# uv pinado com checksum (mesma versão do target cloud-home upstream).
ARG UV_VERSION=0.13.4
ARG UV_SHA256_X86_64=2b428396f12572d4429cf210ca234dd599a33b3af0958a4d5ed569d63e3f344f
ARG UV_SHA256_AARCH64=1ae72b4718729e2ccc4f1ae2c6d1e531ca8467800e0546e9130b3886023a60ab
ARG TARGETARCH
RUN set -eu; \
    case "$TARGETARCH" in \
      amd64) uv_arch=x86_64; uv_sha256="$UV_SHA256_X86_64" ;; \
      arm64) uv_arch=aarch64; uv_sha256="$UV_SHA256_AARCH64" ;; \
      *) echo "arquitetura sem uv pinado: $TARGETARCH" >&2; exit 1 ;; \
    esac; \
    mkdir -p /tmp/uv-install; \
    curl -fsSL -o /tmp/uv-install/uv.tar.gz \
      "https://github.com/astral-sh/uv/releases/download/${UV_VERSION}/uv-${uv_arch}-unknown-linux-gnu.tar.gz"; \
    echo "${uv_sha256}  /tmp/uv-install/uv.tar.gz" | sha256sum -c -; \
    tar -xzf /tmp/uv-install/uv.tar.gz -C /tmp/uv-install --strip-components=1; \
    install -m 0755 /tmp/uv-install/uv /tmp/uv-install/uvx /usr/local/bin/; \
    uv --version | grep -qF "uv ${UV_VERSION}"; \
    rm -rf /tmp/uv-install

# GitHub CLI pinado com checksum por arquitetura. O login persiste via
# GH_CONFIG_DIR dentro de /app (definido abaixo e no entrypoint).
ARG GH_VERSION=2.108.0
RUN set -eu; \
    arch="$(dpkg --print-architecture)"; \
    case "$arch" in \
      amd64) sha=09e70fd99387e52be0194131aafbac111d3404970ccc0a936f77654bba5f691e ;; \
      arm64) sha=46bb1b078dc84ce817b6a14dc1eeb3e1d7c7e6c16f61a84b73ed8a2f4466df02 ;; \
      *) echo "arquitetura sem gh pinado: $arch" >&2; exit 1 ;; \
    esac; \
    curl -fsSL -o /tmp/gh.tar.gz \
      "https://github.com/cli/cli/releases/download/v${GH_VERSION}/gh_${GH_VERSION}_linux_${arch}.tar.gz"; \
    echo "${sha}  /tmp/gh.tar.gz" | sha256sum -c -; \
    tar -xzf /tmp/gh.tar.gz -C /tmp; \
    install -m 0755 "/tmp/gh_${GH_VERSION}_linux_${arch}/bin/gh" /usr/local/bin/gh; \
    rm -rf /tmp/gh.tar.gz "/tmp/gh_${GH_VERSION}_linux_${arch}"; \
    gh --version; git --version

# A Vertra monta o disco persistente sobre /app e esconderia o código:
# código sai de /app para /opt/openmausbot, estado fica em /app.
RUN cp -a /app /opt/openmausbot \
  && rm -rf /app \
  && mkdir -p /app \
  && printf '#!/bin/sh\nexec node /opt/openmausbot/dist-server/openmausbot.js "$@"\n' > /usr/local/bin/openmausbot \
  && chmod 0755 /usr/local/bin/openmausbot

# Ponte até o workflow destravar: SubQ como provedor de primeira classe
# injetado no bundle (fleet + key kind + frontend). A tela IA lista
# instâncias do fleet do servidor, não o catálogo de presets — por isso
# o preset sozinho não aparecia. Âncora que não casa quebra o build.
COPY vertra/patch-subq.py /tmp/patch-subq.py
RUN python3 /tmp/patch-subq.py /opt/openmausbot && rm /tmp/patch-subq.py

COPY vertra/entrypoint.sh /usr/local/bin/vertra-entrypoint.sh
RUN chmod 0755 /usr/local/bin/vertra-entrypoint.sh

ENV HOME=/app/home \
    OMB_DATA_DIR=/app/.openmausbot \
    GH_CONFIG_DIR=/app/.openmausbot/gh \
    GIT_CONFIG_GLOBAL=/app/.openmausbot/gitconfig \
    OMB_STATIC_DIR=/opt/openmausbot/dist \
    OMB_DUCKDB_DIR=/opt/openmausbot/duckdb \
    OMB_LAN=1 \
    OMB_SERVER_IMAGE=1 \
    NODE_ENV=production

WORKDIR /opt/openmausbot
EXPOSE 8799

# A Vertra ignora USER e HEALTHCHECK; o entrypoint assume o resto.
# tini como PID 1 coleta os órfãos dos bots, igual à imagem upstream.
ENTRYPOINT ["/usr/bin/tini", "-s", "--", "/bin/sh", "/usr/local/bin/vertra-entrypoint.sh"]
