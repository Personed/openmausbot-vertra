#!/usr/bin/env python3
"""Injeta SubQ e o login do dono no bundle da imagem oficial.

Login single-user: POST /api/auth/password confere e-mail/senha
contra OMB_OWNER_EMAIL + OMB_OWNER_PASSWORD_HASH (scrypt) das
variáveis da app e emite a mesma sessão admin do pareamento
(sessions.issue, sem campo email: sessão com e-mail fora da
allow-list de sign-in é revogada na revalidação). Pareamento
some: rotas de código/OTP/cli-login respondem 404 no dispatch e
a tela vira só e-mail/senha. Sem as variáveis, login responde
404 e ninguém entra (o entrypoint nem sobe).

A tela Configurações -> IA lista instâncias do fleet do servidor
(API_KEY_FLEET/DEFAULT_FLEET), não o catálogo de presets. Para o SubQ
aparecer com campo de chave próprio, ele precisa existir como "key kind"
em todas as camadas, igual ao OpenRouter:

  servidor: fleet, PROVIDER_KEY_KINDS/DEFAULT_URLS, OWN_KEY_ENVS, schema
            de config, overlay de env, sync cfg->environment da
            instância, KEY_PROVIDERS, registro de credenciais;
  frontend: mapa instância->key kind, lista de chaves (AdminOnly),
            slot de credencial, mapa driver, i18n pt-BR/en.

Cada âncora é texto exato do bundle buildado do fonte (ghcr.io/personed/openmausbot:sha-<commit>) e precisa casar pelo menos
uma vez; se o upstream mudar a forma, o build quebra alto em vez de
entregar imagem sem SubQ em silêncio. Quando o workflow buildar do
fork, este patch sai e o código fonte assume.

Cache: os assets são servidos com "immutable" por 1 ano e o nome de
cada chunk carrega o hash do conteúdo. Alterar um chunk sem renomear
mistura frontend velho (cache) com servidor novo. Por isso, depois de
patchar, todo chunk alterado — e todo chunk que o referencia, em
cascata, igual ao Vite — ganha nome com hash novo e todas as
referências (imports, preload, HTML) são reescritas. O immutable do
upstream fica intacto.
"""
import base64
import glob
import hashlib
import json
import os
import re
import sys

ROOT = sys.argv[1] if len(sys.argv) > 1 else "/opt/openmausbot"
SERVER = sorted(glob.glob(os.path.join(ROOT, "dist-server", "*.js")))
FRONT = sorted(glob.glob(os.path.join(ROOT, "dist", "assets", "*.js")))


# --- login do dono: handler injetado após emailSignInRoute ---
# Formato do hash: scrypt$N$r$p$salt$hash (base64url), gerado fora da
# Vertra (README). Rate limit próprio: 5 falhas/15min por fonte trava
# 15min, teto global 50/15min trava 5min, máx. 2 scrypt simultâneos.
OWNER_AUTH_JS = r"""
var __ombPwCrypto=require("node:crypto"),__ombPwFailures=new Map,__ombPwGlobal={count:0,windowStart:0,lockedUntil:0},__ombPwInFlight=new Map,__ombPwInFlightTotal=0,__ombPwWarned=!1;
var __ombBlockedAuthPaths=["/api/auth/pair","/api/pair","/api/auth/pairing","/api/auth/email/start","/api/auth/email/verify","/api/auth/email/app-verify","/api/auth/member-code","/api/auth/cli-login","/pair/extension","/api/auth/extension-login","/api/team/phone-pairing"];
function __ombAuthRouteBlocked(path4){return __ombBlockedAuthPaths.some(p=>path4===p||path4.startsWith(p+"/"))}
function __ombPwConfig(){
  let email=String(process.env.OMB_OWNER_EMAIL??"").trim().toLowerCase(),raw=String(process.env.OMB_OWNER_PASSWORD_HASH??"").trim();
  if(!email||email.length>320||!email.includes("@")||!raw)return null;
  let parts=raw.split("$");
  if(parts.length!==6||parts[0]!=="scrypt")return null;
  let N=Number(parts[1]),r=Number(parts[2]),p=Number(parts[3]);
  if(!Number.isSafeInteger(N)||N<16384||N>262144||(N&(N-1))!==0)return null;
  if(!Number.isSafeInteger(r)||r<8||r>16||!Number.isSafeInteger(p)||p<1||p>4)return null;
  if(!/^[A-Za-z0-9_-]+={0,2}$/.test(parts[4])||!/^[A-Za-z0-9_-]+={0,2}$/.test(parts[5]))return null;
  let salt=Buffer.from(parts[4],"base64url"),hash=Buffer.from(parts[5],"base64url");
  if(salt.length<16||salt.length>64||hash.length<32||hash.length>64)return null;
  let maxmem=128*r*(N+p)+8*1024*1024;
  if(maxmem>768*1024*1024)return null;
  return{email,N,r,p,salt,hash,maxmem};
}
function __ombPwRetryAfterMs(source,now){
  let retry=0;
  if(__ombPwGlobal.lockedUntil>now)retry=Math.max(retry,__ombPwGlobal.lockedUntil-now);
  let entry=__ombPwFailures.get(source);
  if(entry&&entry.lockedUntil>now)retry=Math.max(retry,entry.lockedUntil-now);
  return retry;
}
function __ombPwNoteFailure(source,now){
  let g=__ombPwGlobal;
  if(now-g.windowStart>900000){g.count=0;g.windowStart=now}
  g.count+=1;
  if(g.count>=50){g.lockedUntil=now+300000;g.count=0;g.windowStart=now}
  let entry=__ombPwFailures.get(source);
  if(!entry){
    if(__ombPwFailures.size>=10000){
      for(let[key,value]of __ombPwFailures)if(value.lockedUntil<=now&&now-value.windowStart>900000)__ombPwFailures.delete(key);
      if(__ombPwFailures.size>=10000)__ombPwFailures.delete(__ombPwFailures.keys().next().value);
    }
    entry={count:0,windowStart:now,lockedUntil:0};
    __ombPwFailures.set(source,entry);
  }
  if(now-entry.windowStart>900000){entry.count=0;entry.windowStart=now}
  entry.count+=1;
  if(entry.count>=5){entry.lockedUntil=now+900000;entry.count=0;entry.windowStart=now}
}
async function passwordSignInRoute(deps,req,res,path4,method){
  if(path4!=="/api/auth/password")return!1;
  if(method!=="POST")return res.setHeader("allow","POST"),json2(res,405,{error:"method not allowed",code:"password_method_not_allowed"}),!0;
  let refusal=deps.refusal?.();
  if(refusal)return json2(res,403,{error:refusal,code:"password_refused"}),!0;
  if(!/^application\/json\b/i.test(String(req.headers["content-type"]??"")))return json2(res,415,{error:"send the sign-in request as JSON (content-type: application/json)",code:"password_bad_request"}),!0;
  let fetchSite=String(req.headers["sec-fetch-site"]??"").trim().toLowerCase();
  if(!provesSameOrigin(req)||(fetchSite&&fetchSite!=="same-origin"&&fetchSite!=="none"))return json2(res,403,{error:"forbidden: cross-origin request",code:"password_cross_origin"}),!0;
  let config=__ombPwConfig();
  if(!config){
    if(!__ombPwWarned){__ombPwWarned=!0;console.warn("password sign-in is not configured: set OMB_OWNER_EMAIL and a valid OMB_OWNER_PASSWORD_HASH (scrypt$N$r$p$salt$hash, base64url)")}
    return json2(res,404,{error:"password sign-in is not set up",code:"password_not_configured"}),!0;
  }
  let source=requestSource(req),retryAfterMs=__ombPwRetryAfterMs(source,Date.now());
  if(retryAfterMs>0){
    let seconds=Math.ceil(retryAfterMs/1e3);
    return res.setHeader("retry-after",String(seconds)),json2(res,429,{error:"too many sign-in attempts; try again later",code:"password_too_many",retryAfterSeconds:seconds}),!0;
  }
  let body;
  try{body=await readBody(req,4096)}catch(error){
    let status=error&&typeof error.status==="number"&&(error.status===400||error.status===413)?error.status:400;
    return json2(res,status,{error:"send the sign-in request as JSON (content-type: application/json)",code:"password_bad_request"}),!0;
  }
  let email=typeof body?.email==="string"?body.email.trim().toLowerCase():"",password=typeof body?.password==="string"?body.password:"",label=typeof body?.label==="string"?body.label:"";
  if(!email||email.length>320||!password||password.length>1024)return json2(res,400,{error:"send email and password",code:"password_bad_request"}),!0;
  if(__ombPwInFlightTotal>=2||(__ombPwInFlight.get(source)??0)>=1)return res.setHeader("retry-after","1"),json2(res,429,{error:"too many sign-in attempts; try again later",code:"password_too_many",retryAfterSeconds:1}),!0;
  __ombPwInFlightTotal+=1;
  __ombPwInFlight.set(source,(__ombPwInFlight.get(source)??0)+1);
  try{
    let emailDigest=__ombPwCrypto.createHash("sha256").update(email).digest(),ownerDigest=__ombPwCrypto.createHash("sha256").update(config.email).digest(),emailOk=__ombPwCrypto.timingSafeEqual(emailDigest,ownerDigest);
    let salt=emailOk?config.salt:Buffer.alloc(config.salt.length),expected=emailOk?config.hash:Buffer.alloc(config.hash.length);
    let derived=await new Promise((resolve,reject)=>__ombPwCrypto.scrypt(password,salt,config.hash.length,{N:config.N,r:config.r,p:config.p,maxmem:config.maxmem},(error,key)=>error?reject(error):resolve(key)));
    let passwordOk=derived.length===expected.length&&__ombPwCrypto.timingSafeEqual(derived,expected);
    if(!emailOk||!passwordOk){
      __ombPwNoteFailure(source,Date.now());
      console.warn(`password sign-in refused from ${source}`);
      return json2(res,401,{error:"invalid email or password",code:"password_invalid"}),!0;
    }
    __ombPwFailures.delete(source);
    let issued=deps.sessions.issue({label:label.trim().slice(0,80)||labelFromUserAgent(req.headers["user-agent"]),scopes:["admin","client"]});
    let secure=requestOrigin(req)?.startsWith("https://")===!0;
    return res.setHeader("set-cookie",serializeSessionCookie(deps.cookieName,issued.token,{secure,maxAgeSeconds:cookieMaxAgeSeconds(issued.session)})),json2(res,200,{session:issued.session,environment:deps.environment()}),!0;
  }finally{
    __ombPwInFlightTotal-=1;
    let remaining=(__ombPwInFlight.get(source)??1)-1;
    if(remaining>0)__ombPwInFlight.set(source,remaining);else __ombPwInFlight.delete(source);
  }
}
"""

OWNER_DISPATCH_JS = (
    'if(__ombAuthRouteBlocked(path4))return json2(res,404,{error:"not found",code:"auth_route_disabled"});'
    'if(path4==="/api/auth/password")return await passwordSignInRoute({sessions:sessions2,cookieName:SESSION_COOKIE,'
    'refusal:()=>HOSTED_WORKSPACE||CLOUD_TEAM?"Sign in through the workspace portal.":null,'
    'environment:()=>environmentDescriptor({environmentId:ENVIRONMENT_ID,...PLACE_NAME,desktopManaged:DESKTOP_MANAGED,'
    'emailSignIn:!1,sharedComputers:lendingEnabled(),cloudHome:!!CLOUD_HOME,cloudTeam:CLOUD_TEAM!==null,'
    'ownHome:ownHome.takesMove(),cloudBotMove:cloudTakesMove(),botLink:botLink.accepts()})},req,res,path4,method);'
)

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
     'cfg.openrouter={...cfg.openrouter},process.env.OMB_OPENROUTER_API_KEY!==void 0&&(cfg.openrouter.key=process.env.OMB_OPENROUTER_API_KEY)',
     'cfg.openrouter={...cfg.openrouter},process.env.OMB_OPENROUTER_API_KEY!==void 0&&(cfg.openrouter.key=process.env.OMB_OPENROUTER_API_KEY),cfg.subq={...cfg.subq},process.env.OMB_SUBQ_API_KEY!==void 0&&(cfg.subq.key=process.env.OMB_SUBQ_API_KEY)'),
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
    # --- servidor: handler de login após emailSignInRoute ---
    (SERVER,
     'environment:deps.environment()}),!0}import{createPublicKey as createPublicKey2}from"node:crypto";',
     'environment:deps.environment()}),!0}' + OWNER_AUTH_JS + 'import{createPublicKey as createPublicKey2}from"node:crypto";'),
    # --- servidor: bloqueio de pareamento + rota de senha no dispatch ---
    (SERVER,
     'let path4=url2.pathname,method=req.method??"GET";',
     'let path4=url2.pathname,method=req.method??"GET";' + OWNER_DISPATCH_JS),
    (SERVER,
     '"/api/auth/member-code",CLI_LOGIN_PATH]}',
     '"/api/auth/member-code","/api/auth/password",CLI_LOGIN_PATH]}'),
    # --- frontend: tela de login e-mail/senha (PairPage no index) ---
    (FRONT, '[N,A]=i.useState(n&&!e?"email":"code")', '[N,A]=i.useState("email")'),
    (FRONT, '[T,he]=i.useState(()=>wt(e))', '[T,he]=i.useState(!1)'),
    (FRONT,
     'return e==="email"?n?a("pair.intro.emailSent",{email:o}):a("pair.intro.email"):',
     'return e==="email"?a("pair.passwordIntro"):'),
    (FRONT,
     'onChange:u=>{fe(u.target.value),O(!1),Y("")}',
     'onChange:u=>fe(u.target.value)'),
    (FRONT,
     '!H&&se(c)?t.jsxs("div",{"data-team-sign-in":!0',
     '!1?t.jsxs("div",{"data-team-sign-in":!0'),
    (FRONT,
     'const s=Ye();if(s){const r=await $e(s);',
     'const s=Ye();if(!1){const r=await $e(s);'),
    (FRONT,
     'async function ye(u){u.preventDefault(),h(!0),w(null);const k=j?await Ke({email:b,code:F,label:p}):await Ve(b);if(h(!1),!k.ok){w(k.error);return}if(j){location.replace(ae(location.search));return}O(!0)}',
     'async function ye(u){u.preventDefault(),h(!0),w(null);let k;try{k=await D("/api/auth/password",{method:"POST",credentials:"same-origin",headers:{"content-type":"application/json"},body:JSON.stringify({email:b.trim(),password:F,label:p})})}catch(e2){h(!1),w(a("pair.unreachable",{error:e2 instanceof Error?e2.message:String(e2)}));return}if(h(!1),k.ok){location.replace("/");return}w(a("pair.passwordFailed"))}'),
    (FRONT,
     'className:I}),j?t.jsxs(t.Fragment,{children:[t.jsx("label",{className:_,htmlFor:"signin-code",children:a("pair.emailCode")}),t.jsx("input",{id:"signin-code",value:F,onChange:u=>Y(u.target.value),placeholder:"12345678",autoComplete:"one-time-code",inputMode:"numeric",spellCheck:!1,className:`${I} font-mono text-[15px] tracking-[0.12em]`}),',
     'className:I}),t.jsxs(t.Fragment,{children:[t.jsx("label",{className:_,htmlFor:"signin-password",children:a("logins.password")}),t.jsx("input",{id:"signin-password",type:"password",value:F,onChange:u=>Y(u.target.value),autoComplete:"current-password",spellCheck:!1,className:I}),'),
    (FRONT,
     'id:"signin-label",value:p,onChange:u=>m(u.target.value),maxLength:80,className:I})]}):null,S?',
     'id:"signin-label",value:p,onChange:u=>m(u.target.value),maxLength:80,className:I})]}),S?'),
    (FRONT,
     'disabled:x||!b.includes("@")||j&&F.replace(/\\D/g,"").length<8,className:oe,children:a(x?j?"pair.signingIn":"pair.sending":j?"pair.signIn":"cloudBuy.signIn.send")',
     'disabled:x||!b.includes("@")||!F,className:oe,children:a(x?"pair.signingIn":"pair.signIn")'),
    (FRONT,
     ',j?t.jsx("button",{type:"button",onClick:()=>O(!1),className:"mt-3 w-full text-[13px] text-ink-secondary underline",children:a("pair.resend")}):null,t.jsx("button",{type:"button",onClick:()=>Z("code"),className:"mt-3 w-full text-[13px] text-ink-secondary underline",children:a("pair.useCode")})',
     ''),
    # --- frontend: pontos de entrada do pareamento somem ---
    (FRONT,
     'const _=()=>({type:"toggleAppSettings",open:!0,section:"phone",phonePairing:!0});',
     'const _=()=>({type:"toggleAppSettings",open:!0,section:"devices"});'),
    (FRONT, 'function ie(){return f=!0,_()}', 'function ie(){return f=!1,_()}'),
    (FRONT,
     'function la(e,n){return e.kind==="managed"',
     'function la(e,n){return null;return e.kind==="managed"'),
    (FRONT,
     'e.jsx("button",{type:"button",className:"ui-button ui-button-md",onClick:c,children:s("sidebar.menu.connectPhone")}),',
     ''),
    (FRONT, '...r?["bots","apps","phone"]:[]', '...r?["bots","apps"]:[]'),
    (FRONT, '...r&&!e.phonePaired?["phone"]:[],', ''),
    (FRONT,
     'actions:a&&n.length>0&&e.jsx("button",{type:"button","data-add-group":t,"data-phone-pairing-action":t==="phones"?"":void 0',
     'actions:a&&t!=="phones"&&n.length>0&&e.jsx("button",{type:"button","data-add-group":t,"data-phone-pairing-action":t==="phones"?"":void 0'),
    (FRONT,
     'a&&e.jsx("button",{type:"button","data-add-empty":t,"data-add-group":t,"data-phone-pairing-action":t==="phones"?"":void 0',
     'a&&t!=="phones"&&e.jsx("button",{type:"button","data-add-empty":t,"data-add-group":t,"data-phone-pairing-action":t==="phones"?"":void 0'),
    (FRONT,
     '{kind:"phone",title:s("devicesPage.add.phone"),subtitle:s("devicesPage.add.phoneLine",{app:T()}),icon:e.jsx(sa,{size:16})},',
     ''),
    (FRONT, 'Fn()?(tt.current=!0,te("phone",gs)):', '!1?(tt.current=!0,te("phone",gs)):'),
    (FRONT,
     'a&&e.jsx("button",{type:"button",className:"ui-button shrink-0","data-pair-again":"",onClick:a,children:s("remote.devices.pairAgain")})',
     '!1&&e.jsx("button",{type:"button",className:"ui-button shrink-0","data-pair-again":"",onClick:a,children:s("remote.devices.pairAgain")})'),
    (FRONT,
     'te=l.useCallback((u,N,D=null)=>{J(null),V(null),M({start:u,from:N,keys:Ft(),ask:D})},[])',
     'te=l.useCallback((u,N,D=null)=>{if(u==="phone")return;J(null),V(null),M({start:u,from:N,keys:Ft(),ask:D})},[])'),
    (FRONT,
     'function $r({initialSession:e=null,initialPairingCodes:t=!0,cloudHome:i=!1,focusRequest:a=0,team:s,teamPhoneBlocked:o=null,simple:u=!1,reveal:d=!0,placeName:y="",forComputer:f=!1,address:c=null}){',
     'function $r({initialSession:e=null,initialPairingCodes:t=!0,cloudHome:i=!1,focusRequest:a=0,team:s,teamPhoneBlocked:o=null,simple:u=!1,reveal:d=!0,placeName:y="",forComputer:f=!1,address:c=null}){return null;'),
    (FRONT,
     'function ri({c:e,state:t,ask:i=null,codeView:a}){',
     'function ri({c:e,state:t,ask:i=null,codeView:a}){return null;'),
    # share link guest também é acesso sem login: some
    (FRONT,
     'actions:a&&e.jsx("button",{type:"button","data-share-open":"",onClick:a',
     'actions:!1&&e.jsx("button",{type:"button","data-share-open":"",onClick:a'),
]


# i18n: só pt-BR e en; os outros locales caem no fallback.
I18N = [
    ('"keys.openrouter.label":"Chave de API do OpenRouter"',
     '"keys.openrouter.label":"Chave de API do OpenRouter","keys.subq.label":"Chave de API da SubQ","keys.purpose.subq":"Modelos Savant da SubQ com a sua chave."'),
    ('"keys.openrouter.label":"OpenRouter API key"',
     '"keys.openrouter.label":"OpenRouter API key","keys.subq.label":"SubQ API key","keys.purpose.subq":"SubQ Savant models with your own key."'),
    ('"pair.signIn":"Sign in"',
     '"pair.signIn":"Sign in","pair.passwordIntro":"Sign in with your email and password.","pair.passwordFailed":"Email or password is incorrect."'),
    ('"pair.signIn":"Entrar"',
     '"pair.signIn":"Entrar","pair.passwordIntro":"Entre com seu e-mail e senha.","pair.passwordFailed":"E-mail ou senha incorretos."'),
]


CHANGED_FRONT = set()


def apply(files, anchor, replacement):
    hits = 0
    for path in files:
        with open(path, encoding="utf-8", errors="ignore") as f:
            text = f.read()
        if anchor in text:
            hits += text.count(anchor)
            with open(path, "w", encoding="utf-8") as f:
                f.write(text.replace(anchor, replacement))
            if files is FRONT:
                CHANGED_FRONT.add(path)
    return hits


def _stem(filename):
    base = filename[:-len(".js")]
    stem, sep, h = base.rpartition("-")
    if sep and re.fullmatch(r"[A-Za-z0-9_-]{8}", h):
        return stem, h
    return base, ""


def rename_changed_chunks():
    """Renomeia chunks alterados com hash novo e reescreve referências.

    A cascata é a mesma do Vite: quem referencia um chunk renomeado
    muda de conteúdo, então também é renomeado, até fechar o grafo.
    O hash sai do conteúdo com as referências aos chunks renomeados
    trocadas pelo stem (sem hash): determinístico e sem o problema
    circular de hash depender do nome do vizinho.
    """
    if not CHANGED_FRONT:
        print("rename: nenhum chunk do frontend alterado")
        return True
    contents = {}
    for path in FRONT:
        with open(path, "rb") as f:
            contents[path] = f.read()
    by_name = {os.path.basename(p): p for p in FRONT}

    # Fecho: alterados + quem os referencia, recursivamente.
    ref_pat = re.compile(rb"[A-Za-z0-9_.-]+-[A-Za-z0-9_-]{8}\.js")
    referrers = {}
    for name, path in by_name.items():
        for ref in {m.decode() for m in ref_pat.findall(contents[path])}:
            if ref in by_name and ref != name:
                referrers.setdefault(ref, set()).add(name)
    closure = {os.path.basename(p) for p in CHANGED_FRONT}
    queue = list(closure)
    while queue:
        for referrer in referrers.get(queue.pop(), ()):
            if referrer not in closure:
                closure.add(referrer)
                queue.append(referrer)

    # Nomes novos, sem colidir com nenhum nome existente ou atribuído.
    taken = set(by_name)
    stem_of = {n: _stem(n)[0] for n in closure}
    rename = {}
    for name in sorted(closure):
        stem, old_hash = _stem(name)
        canonical = ref_pat.sub(
            lambda m: ((stem_of[m.group().decode()] + ".js").encode()
                       if m.group().decode() in stem_of else m.group()),
            contents[by_name[name]])
        salt = 0
        while True:
            digest = hashlib.sha256(
                canonical + (b"" if not salt else b"#" + str(salt).encode())
            ).digest()
            h = base64.urlsafe_b64encode(digest).decode().rstrip("=")[:8]
            candidate = f"{stem}-{h}.js"
            if h != old_hash and candidate not in taken:
                break
            salt += 1
        rename[name] = candidate
        taken.add(candidate)

    # Reescreve referências em todo o dist e no dist-server.
    ref_re = ref_pat
    scan = []
    for dirpath, _dirs, files in os.walk(os.path.join(ROOT, "dist")):
        for fn in files:
            if fn.rsplit(".", 1)[-1] in ("js", "css", "html", "json",
                                         "webmanifest", "txt", "map"):
                scan.append(os.path.join(dirpath, fn))
    scan += SERVER
    for path in scan:
        with open(path, "rb") as f:
            data = f.read()
        new = ref_re.sub(
            lambda m: (rename[m.group().decode()].encode()
                       if m.group().decode() in rename else m.group()), data)
        if new != data:
            with open(path, "wb") as f:
                f.write(new)

    # Renomeia via nome temporário para nunca colidir no caminho.
    assets = os.path.dirname(FRONT[0])
    for old_name, new_name in rename.items():
        os.rename(os.path.join(assets, old_name),
                  os.path.join(assets, new_name + ".renaming"))
    for old_name, new_name in rename.items():
        os.rename(os.path.join(assets, new_name + ".renaming"),
                  os.path.join(assets, new_name))

    # Prova interna: nenhum nome antigo pode sobrar em referência.
    leftovers = []
    for path in scan:
        final = path
        base = os.path.basename(path)
        if base in rename:
            final = os.path.join(os.path.dirname(path), rename[base])
        with open(final, "rb") as f:
            data = f.read()
        if any(m.decode() in rename for m in ref_re.findall(data)):
            leftovers.append(final)
    if leftovers:
        print(f"ERRO: referências a nomes antigos sobraram em {leftovers}",
              file=sys.stderr)
        return False
    direct = sorted(os.path.basename(p) for p in CHANGED_FRONT)
    print(f"rename: {len(rename)} chunks com hash novo "
          f"({len(direct)} patchados + cascata de referências); "
          f"ex.: " + ", ".join(f"{n} -> {rename[n]}" for n in direct[:3]))
    return True



def verify_frontend_integrity():
    """Prova de integridade do frontend depois do rename.

    Toda referência a asset (imports, preload, HTML) precisa apontar
    para arquivo existente. Referência quebrada aqui é o que mistura
    chunks de versões diferentes no navegador e derruba a UI com TDZ
    em chunk compartilhado; melhor quebrar o build. Também grava
    dist/build-stamp.json para conferir de fora qual build está no ar
    (GET /build-stamp.json) sem depender do painel.
    """
    dist = os.path.join(ROOT, "dist")
    existing = set()
    for dirpath, _dirs, files in os.walk(dist):
        for fn in files:
            existing.add(os.path.relpath(os.path.join(dirpath, fn), dist))
    ref_pat = re.compile(r"(?:assets/|\./)([A-Za-z0-9_-]+-[A-Za-z0-9_-]{8}\.(?:js|css))")
    missing = {}
    for dirpath, _dirs, files in os.walk(dist):
        for fn in files:
            if fn.rsplit(".", 1)[-1] not in ("js", "css", "html", "json",
                                             "webmanifest", "txt"):
                continue
            path = os.path.join(dirpath, fn)
            with open(path, encoding="utf-8", errors="ignore") as f:
                text = f.read()
            for ref in set(ref_pat.findall(text)):
                if f"assets/{ref}" not in existing and ref not in existing:
                    missing.setdefault(ref, []).append(
                        os.path.relpath(path, dist))
    if missing:
        for ref, where in sorted(missing.items())[:10]:
            print(f"ERRO: asset referenciado e ausente: {ref} "
                  f"(em {', '.join(where[:3])})", file=sys.stderr)
        return False
    with open(os.path.join(dist, "index.html"), "rb") as f:
        index_hash = hashlib.sha256(f.read()).hexdigest()[:16]
    stamp = {"patch": "subq+owner-auth", "indexHtmlSha256": index_hash,
             "assets": len(existing)}
    with open(os.path.join(dist, "build-stamp.json"), "w",
              encoding="utf-8") as f:
        json.dump(stamp, f)
    print(f"integridade do frontend: ok ({len(existing)} arquivos, "
          f"index {index_hash}); carimbo em /build-stamp.json")
    return True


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
    if not rename_changed_chunks():
        return 1
    if not verify_frontend_integrity():
        return 1
    print("SubQ + login do dono injetados no bundle")
    return 0


if __name__ == "__main__":
    sys.exit(main())
