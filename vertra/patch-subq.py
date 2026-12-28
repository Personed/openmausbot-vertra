#!/usr/bin/env python3
"""Injeta SubQ como provedor de primeira classe no bundle da imagem oficial.

A tela Configurações -> IA lista instâncias do fleet do servidor
(API_KEY_FLEET/DEFAULT_FLEET), não o catálogo de presets. Para o SubQ
aparecer com campo de chave próprio, ele precisa existir como "key kind"
em todas as camadas, igual ao OpenRouter:

  servidor: fleet, PROVIDER_KEY_KINDS/DEFAULT_URLS, OWN_KEY_ENVS, schema
            de config, overlay de env, sync cfg->environment da
            instância, KEY_PROVIDERS, registro de credenciais;
  frontend: mapa instância->key kind, lista de chaves (AdminOnly),
            slot de credencial, mapa driver, i18n pt-BR/en.

Cada âncora é texto exato do bundle v0.1.223 e precisa casar pelo menos
uma vez; se o upstream mudar a forma, o build quebra alto em vez de
entregar imagem sem SubQ em silêncio. Quando o workflow buildar do
fork, este patch sai e o código fonte assume.
"""
import glob
import json
import os
import sys

ROOT = sys.argv[1] if len(sys.argv) > 1 else "/opt/openmausbot"
SERVER = sorted(glob.glob(os.path.join(ROOT, "dist-server", "*.js")))
FRONT = sorted(glob.glob(os.path.join(ROOT, "dist", "assets", "*.js")))

# (arquivos, âncora, substituição)
PATCHES = [
    # --- servidor: instância no fleet (é isto que lista na tela IA) ---
    (SERVER,
     '[OPENROUTER_API_INSTANCE]:{driver:"openai-compat",displayName:"OpenRouter",access:"api",icon:{kind:"preset",preset:"openrouter"},config:{url:"https://openrouter.ai/api/v1",apiKeyEnv:"OMB_OPENROUTER_API_KEY"}}',
     '[OPENROUTER_API_INSTANCE]:{driver:"openai-compat",displayName:"OpenRouter",access:"api",icon:{kind:"preset",preset:"openrouter"},config:{url:"https://openrouter.ai/api/v1",apiKeyEnv:"OMB_OPENROUTER_API_KEY"}},subq:{driver:"openai-compat",displayName:"SubQ",access:"api",config:{url:"https://api.subq.ai/v1",apiKeyEnv:"OMB_SUBQ_API_KEY"}}'),
    # --- servidor: key kind + URL padrão (teste de chave /models) ---
    (SERVER,
     '"greenference","modelgo","meta"],DEFAULT_URLS=',
     '"greenference","modelgo","meta","subq"],DEFAULT_URLS='),
    (SERVER,
     'meta:"https://api.meta.ai/v1"}',
     'meta:"https://api.meta.ai/v1",subq:"https://api.subq.ai/v1"}'),
    # --- servidor: chave própria não cai no fallback openaiCompat ---
    (SERVER,
     'OWN_KEY_ENVS=new Set(["OMB_OPENAI_API_KEY","OMB_OPENROUTER_API_KEY"])',
     'OWN_KEY_ENVS=new Set(["OMB_OPENAI_API_KEY","OMB_OPENROUTER_API_KEY","OMB_SUBQ_API_KEY"])'),
    # --- servidor: schema de config aceita cfg.subq.key ---
    (SERVER,
     'openrouter:external_exports.object({key:secretText}).optional()',
     'openrouter:external_exports.object({key:secretText}).optional(),subq:external_exports.object({key:secretText}).optional()'),
    # --- servidor: overlay de env OMB_SUBQ_API_KEY -> cfg.subq.key ---
    (SERVER,
     'cfg.openrouter={...cfg.openrouter},process.env.OMB_OPENROUTER_API_KEY!==void 0&&(cfg.openrouter.key=\nprocess.env.OMB_OPENROUTER_API_KEY)',
     'cfg.openrouter={...cfg.openrouter},process.env.OMB_OPENROUTER_API_KEY!==void 0&&(cfg.openrouter.key=\nprocess.env.OMB_OPENROUTER_API_KEY),cfg.subq={...cfg.subq},process.env.OMB_SUBQ_API_KEY!==void 0&&(cfg.subq.key=process.env.OMB_SUBQ_API_KEY)'),
    # --- servidor: sync cfg.subq.key -> environment da instância ---
    (SERVER,
     'driver==="openai-compat"&&instanceId===OPENROUTER_API_INSTANCE?cfg.openrouter?.key&&environment.set("OMB_OPENROUTER_API_KEY",cfg.openrouter.key):',
     'driver==="openai-compat"&&instanceId===OPENROUTER_API_INSTANCE?cfg.openrouter?.key&&environment.set("OMB_OPENROUTER_API_KEY",cfg.openrouter.key):driver==="openai-compat"&&instanceId==="subq"?cfg.subq?.key&&environment.set("OMB_SUBQ_API_KEY",cfg.subq.key):'),
    # --- servidor: KEY_PROVIDERS (config exportada por instância) ---
    (SERVER,
     '{id:"openrouter",label:"OpenRouter",for:["openrouter"],config:keyed("openrouter")}',
     '{id:"openrouter",label:"OpenRouter",for:["openrouter"],config:keyed("openrouter")},{id:"subq",label:"SubQ",for:["subq"],config:keyed("subq")}'),
    # --- servidor: seções de patch de config ---
    (SERVER,
     '"deepseek","openai","openrouter","openaiCompat","composio"',
     '"deepseek","openai","openrouter","subq","openaiCompat","composio"'),
    # --- servidor: rota de teste de chave lê cfg.subq ---
    (SERVER,
     'meta:cfg2.meta,xai:cfg2.xai}[kind2]',
     'meta:cfg2.meta,xai:cfg2.xai,subq:cfg2.subq}[kind2]'),
    # --- servidor: registro de credencial subqApiKey ---
    (SERVER,
     'openrouterApiKey:{label:"OpenRouter API key",description:"Runs models from many providers through OpenRouter.",placeholder:"sk-or-v1-\\u2026",helpUrl:"https://openrouter.ai/keys"}',
     'openrouterApiKey:{label:"OpenRouter API key",description:"Runs models from many providers through OpenRouter.",placeholder:"sk-or-v1-\\u2026",helpUrl:"https://openrouter.ai/keys"},subqApiKey:{label:"SubQ API key",description:"Runs SubQ Savant models with your own key.",placeholder:"Paste your SubQ API key",helpUrl:"https://console.subq.ai/api-keys"}'),
    (SERVER,
     '"metaApiKey","deepseekApiKey"],CUSTOM_SECRET_TARGET=',
     '"metaApiKey","deepseekApiKey","subqApiKey"],CUSTOM_SECRET_TARGET='),
    (SERVER,
     'case"openrouterApiKey":return!!config.openrouter?.key;',
     'case"openrouterApiKey":return!!config.openrouter?.key;case"subqApiKey":return!!config.subq?.key;'),
    (SERVER,
     'deepseekApiKey:"deepseek"},LOCAL_SERVER=',
     'deepseekApiKey:"deepseek",subqApiKey:"subq"},LOCAL_SERVER='),
    (SERVER,
     '"openrouter.key":{credential:"openrouterApiKey"}',
     '"openrouter.key":{credential:"openrouterApiKey"},"subq.key":{credential:"subqApiKey"}'),
    # --- frontend: instância subq -> key kind subq (campo inline) ---
    (FRONT,
     'openrouter:"openrouter",mistral:"mistral"',
     'openrouter:"openrouter",subq:"subq",mistral:"mistral"'),
    # --- frontend: entrada na lista de chaves ---
    (FRONT,
     '{id:"mistral",section:"ai",labelKey:"keys.mistral.label"',
     '{id:"subq",section:"ai",labelKey:"keys.subq.label",purposeKey:"keys.purpose.subq",name:"SubQ",env:["OMB_SUBQ_API_KEY"],words:["subq","savant"],mark:re("openai-compat"),kind:"key",target:me("subq",{slot:"subqApiKey",placeholder:"\\u2026",href:"https://console.subq.ai/api-keys",test:"subq",analytics:"subq"})},{id:"mistral",section:"ai",labelKey:"keys.mistral.label"'),
    # --- frontend: slot de credencial -> patch de config ---
    (FRONT,
     'case"openrouterApiKey":return{openrouter:{key:t}};',
     'case"openrouterApiKey":return{openrouter:{key:t}};case"subqApiKey":return{subq:{key:t}};'),
    (FRONT,
     '"metaApiKey","deepseekApiKey"]',
     '"metaApiKey","deepseekApiKey","subqApiKey"]'),
    # --- frontend: mapa instância -> driver + seção de credencial ---
    (FRONT,
     'openrouter:"openai-compat",qwen:"qwenAgent"',
     'openrouter:"openai-compat",subq:"openai-compat",qwen:"qwenAgent"'),
    (FRONT,
     'openrouterApiKey:"openrouter",mistralApiKey:"mistral"',
     'openrouterApiKey:"openrouter",subqApiKey:"subq",mistralApiKey:"mistral"'),
]

# i18n: só pt-BR e en; os outros locales caem no fallback.
I18N = [
    ('"keys.openrouter.label":"Chave de API do OpenRouter"',
     '"keys.openrouter.label":"Chave de API do OpenRouter","keys.subq.label":"Chave de API da SubQ","keys.purpose.subq":"Modelos Savant da SubQ com a sua chave."'),
    ('"keys.openrouter.label":"OpenRouter API key"',
     '"keys.openrouter.label":"OpenRouter API key","keys.subq.label":"SubQ API key","keys.purpose.subq":"SubQ Savant models with your own key."'),
]


def apply(files, anchor, replacement):
    hits = 0
    for path in files:
        with open(path, encoding="utf-8", errors="ignore") as f:
            text = f.read()
        if anchor in text:
            hits += text.count(anchor)
            with open(path, "w", encoding="utf-8") as f:
                f.write(text.replace(anchor, replacement))
    return hits


def main():
    failed = []
    for files, anchor, replacement in PATCHES:
        hits = apply(files, anchor, replacement)
        print(f"{'ok ' if hits else 'FALHOU'} x{hits} {anchor[:70]}")
        if not hits:
            failed.append(anchor)
    for anchor, replacement in I18N:
        hits = apply(FRONT, anchor, replacement)
        print(f"{'ok ' if hits else 'FALHOU'} x{hits} i18n {anchor[:50]}")
        if not hits:
            failed.append(anchor)

    # Snapshot do catálogo (preset; a lista da tela não lê daqui, mas
    # mantém o dado coerente para quando o catálogo for ligado).
    snap = os.path.join(ROOT, "dist-server", "model-catalog",
                        "models-dev.snapshot.json")
    try:
        with open(snap, encoding="utf-8") as f:
            doc = json.load(f)
        providers = doc["providers"]
        assert isinstance(providers, dict) and "wallaby" in providers
    except Exception as e:
        print(f"ERRO: snapshot do catálogo inesperado em {snap}: {e}",
              file=sys.stderr)
        return 1
    if "subq" not in providers:
        providers["subq"] = {
            "id": "subq", "name": "SubQ", "env": ["SUBQ_API_KEY"],
            "npm": "@ai-sdk/openai-compatible",
            "api": "https://api.subq.ai/v1", "doc": "https://subq.ai/",
            "models": {
                "subq-savant-1.5": {"name": "Savant 1.5", "reasoning": True,
                                    "attachment": False,
                                    "modalities": {"input": ["text"]},
                                    "limit": {"context": 4000000}},
                "subq-savant-1.4": {"name": "Savant 1.4", "reasoning": True,
                                    "attachment": False,
                                    "modalities": {"input": ["text"]},
                                    "limit": {"context": 4000000}},
            },
        }
        with open(snap, "w", encoding="utf-8") as f:
            json.dump(doc, f, ensure_ascii=False, separators=(",", ":"))
    print("preset SubQ no snapshot do catálogo: ok")

    if failed:
        print(f"ERRO: {len(failed)} âncora(s) não encontrada(s); "
              "bundle mudou de forma, patch precisa de revisão.",
              file=sys.stderr)
        return 1
    print("SubQ injetado no bundle: fleet + key kind + frontend")
    return 0


if __name__ == "__main__":
    sys.exit(main())
