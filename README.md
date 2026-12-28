# openmausbot-vertra

Imagem de deploy do OpenMausBot na Vertra Cloud.

- A imagem base `ghcr.io/personed/openmausbot:sha-<commit>` e construida e publicada pelo workflow `Docker image` (`docker.yml` do upstream) do fork [Personed/OpenMausBot](https://github.com/Personed/OpenMausBot) a cada push na `main` (cada PR mergeada).
- Este repositorio guarda apenas a camada que a Vertra precisa no `Dockerfile`: ferramentas (python3, ffmpeg, gh, pnpm, uv, Claude Code, Codex), codigo copiado para `/opt/openmausbot` (porque `/app` e o disco persistente da Vertra), o patch do SubQ (`vertra/patch-subq.py`) e o entrypoint (`vertra/entrypoint.sh`).
- Caminho principal: o workflow `Vertra deploy` (`.github/workflows/vertra-image.yml` em `Personed/OpenMausBot`) roda quando o `Docker image` termina com sucesso na `main`, clona este repositorio com o deploy key `VERTRA_DEPLOY_KEY`, confere a tag no GHCR, troca a linha `FROM` do `Dockerfile`, atualiza `image-ref.txt` e faz push na `main`. Esse push dispara o rebuild da imagem "OpenMausBot" na Vertra Cloud (Dashboard -> Imagens Docker -> OpenMausBot -> GitHub, vinculada a `Personed/openmausbot-vertra@main`); com "Atualizar os apps automaticamente apos cada build" ligado, o app `OpenMausBot` reinicia na versao nova.
- Fallback: o workflow `sync-image` (`.github/workflows/sync-image.yml`) roda a cada 10 minutos, pega o ultimo run bem-sucedido do `Docker image` na `main` do fork, confere a tag no GHCR, troca a linha `FROM` do `Dockerfile` e faz commit, caso o gatilho imediato tenha falhado.
- Para forcar sem esperar: Actions -> `Vertra deploy` (no fork) -> Run workflow, ou `sync-image` (aqui) -> Run workflow.
- O contexto deste repositorio e pequeno de proposito: o repo grande do OpenMausBot (~215 MB compactado) e recusado pela Vertra (HTTP 413) no build por GitHub.
