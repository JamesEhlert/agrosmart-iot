/**
 * AgroSmart V5 - testes de comportamento do autorizador do API Gateway (v5.34.0).
 * Criado em 2026-12-25 (auditoria das Lambdas de 23/12/2026, pacote 3j; TA-21).
 *
 *   TA-21             valido -> Allow so no recurso certo; vencido, `aud`/`iss` errados, algoritmo
 *                     trocado, sem `kid`, assinatura de outra chave -> Unauthorized (401);
 *   AUTH-JWKS-ERR-01  chaves do Google fora do ar NAO viram "token invalido";
 *   LOG-MIN-01        nenhum UID inteiro, e-mail ou token no log;
 *   LOG-DETAIL-01     nenhum `method_arn` (conta e ID da API) no log;
 *   AUTH-DEP-01       `package.json`/`package-lock.json` fixam a biblioteca `jose`.
 *
 * Sem rede: as chaves sao geradas aqui (node:crypto) e o `fetch` e falso. O autorizador e
 * carregado de novo para cada configuracao de variaveis de ambiente.
 *
 * Rodar:  npm ci --prefix <pasta do autorizador> --ignore-scripts
 *         node --test <este arquivo>
 */
import assert from "node:assert/strict";
import { createHash, createHmac, generateKeyPairSync, sign as cryptoSign } from "node:crypto";
import { existsSync, readFileSync } from "node:fs";
import path from "node:path";
import { test } from "node:test";
import { fileURLToPath, pathToFileURL } from "node:url";

const AQUI = path.dirname(fileURLToPath(import.meta.url));
const NOME = "AgroSmart_Firebase_Authorizer";
// Repositorio privado: backend/LambdasFuncs; repositorio publico: cloud/aws/lambdas.
const PASTA = [
  path.resolve(AQUI, "..", "..", "LambdasFuncs", NOME),
  path.resolve(AQUI, "..", "..", "lambdas", NOME),
].find((p) => existsSync(path.join(p, `${NOME}.mjs`)));
assert.ok(PASTA, "pasta do autorizador nao encontrada");
const ARQUIVO = path.join(PASTA, `${NOME}.mjs`);
const FONTE = readFileSync(ARQUIVO, "utf8");

const PROJETO = "projeto-de-teste";
const NUMERO = "123456789012";
const APP_ID = "YOUR_FIREBASE_APP_ID";
const DONO = "titular@example.com";
const UID_DONO = "UidDoTitularComVinteEOitoChr";
const UID_DEMO = "UidDoConvidadoComVinteOitoCh";
const CONTA_FALSA = "0".repeat(12);
const ARN_BASE = `arn:aws:execute-api:us-east-2:${CONTA_FALSA}:apiteste01/prod`;
const ARN_TEL = `${ARN_BASE}/GET/telemetry`;
const ARN_CMD = `${ARN_BASE}/POST/command`;

// --------------------------------------------------------------------------------------
// Chaves e tokens de mentira
// --------------------------------------------------------------------------------------
function novaChave(kid) {
  const { publicKey, privateKey } = generateKeyPairSync("rsa", { modulusLength: 2048 });
  return { kid, privateKey, jwk: { ...publicKey.export({ format: "jwk" }), kid, alg: "RS256", use: "sig" } };
}
const CHAVE_A = novaChave("chave-a");
const CHAVE_B = novaChave("chave-b");
const CHAVE_INTRUSA = novaChave("chave-a"); // mesmo `kid`, outra chave
const CHAVE_APP = novaChave("appcheck-1");

const b64u = (dado) => Buffer.from(typeof dado === "string" ? dado : JSON.stringify(dado)).toString("base64url");

function assinar(payload, { chave = CHAVE_A, cabecalho = {} } = {}) {
  const cab = { alg: "RS256", typ: "JWT", kid: chave.kid, ...cabecalho };
  for (const k of Object.keys(cab)) {
    if (cab[k] === undefined) delete cab[k];
  }
  const corpo = `${b64u(cab)}.${b64u(payload)}`;
  return `${corpo}.${cryptoSign("RSA-SHA256", Buffer.from(corpo), chave.privateKey).toString("base64url")}`;
}

const agora = () => Math.floor(Date.now() / 1000);

function claimsDono(extra = {}) {
  const t = agora();
  return {
    iss: `https://securetoken.google.com/${PROJETO}`,
    aud: PROJETO,
    auth_time: t - 60,
    user_id: UID_DONO,
    sub: UID_DONO,
    iat: t - 30,
    exp: t + 3600,
    email: DONO,
    email_verified: true,
    ...extra,
  };
}

function claimsDemo(extra = {}) {
  const t = agora();
  return {
    iss: `https://securetoken.google.com/${PROJETO}`,
    aud: PROJETO,
    user_id: UID_DEMO,
    sub: UID_DEMO,
    iat: t - 30,
    exp: t + 900,
    is_demo: true,
    demo_sid: "sessao-demo-0001",
    demo_device_id: "ESP32-TESTE-0001",
    ...extra,
  };
}

function tokenAppCheck(extra = {}, opcoes = {}) {
  const t = agora();
  return assinar(
    {
      iss: `https://firebaseappcheck.googleapis.com/${NUMERO}`,
      aud: [`projects/${NUMERO}`, `projects/${PROJETO}`],
      sub: APP_ID,
      iat: t - 10,
      exp: t + 1800,
      ...extra,
    },
    { chave: CHAVE_APP, ...opcoes }
  );
}

// --------------------------------------------------------------------------------------
// `fetch` falso (a biblioteca jose busca as chaves publicas com o fetch global)
// --------------------------------------------------------------------------------------
const rede = { auth: "ok", app: "ok", chamadas: [] };
const respostaJson = (obj) => ({ status: 200, json: async () => obj });

function instalarFetchFalso() {
  globalThis.fetch = async (url) => {
    const texto = String(url);
    const qual = texto.includes("firebaseappcheck") ? "app" : "auth";
    rede.chamadas.push(qual);
    const modo = rede[qual];
    if (modo === "fora") throw new TypeError("fetch failed");
    if (modo === "prazo") throw new DOMException("The operation was aborted due to timeout", "TimeoutError");
    if (modo === "http500") return { status: 500, json: async () => ({}) };
    if (modo === "nao_json") {
      return {
        status: 200,
        json: async () => {
          throw new SyntaxError("Unexpected token <");
        },
      };
    }
    if (modo === "malformado") return respostaJson({ chaves: "isto nao e um conjunto de chaves" });
    return respostaJson({ keys: qual === "app" ? [CHAVE_APP.jwk] : [CHAVE_A.jwk, CHAVE_B.jwk] });
  };
}
instalarFetchFalso();

// --------------------------------------------------------------------------------------
// Carrega o autorizador com um conjunto de variaveis e captura o log
// --------------------------------------------------------------------------------------
const VARIAVEIS = [
  "FIREBASE_PROJECT_ID",
  "ALLOWED_OWNER_EMAILS",
  "ACCEPT_DEMO_PASS_ON_COMMAND",
  "APPCHECK_MODE",
  "APPCHECK_PROJECT_NUMBER",
  "APPCHECK_APP_IDS",
];
let serie = 0;

async function carregar(env = {}) {
  const completo = {
    FIREBASE_PROJECT_ID: PROJETO,
    ALLOWED_OWNER_EMAILS: DONO,
    APPCHECK_MODE: "log",
    APPCHECK_PROJECT_NUMBER: NUMERO,
    APPCHECK_APP_IDS: APP_ID,
    ...env,
  };
  for (const nome of VARIAVEIS) {
    if (completo[nome] === undefined) delete process.env[nome];
    else process.env[nome] = completo[nome];
  }
  rede.auth = "ok";
  rede.app = "ok";
  rede.chamadas.length = 0;
  serie += 1;
  const modulo = await import(`${pathToFileURL(ARQUIVO).href}?carga=${serie}`);
  return modulo.handler;
}

async function chamar(handler, evento) {
  const linhas = [];
  const original = console.log;
  console.log = (texto) => linhas.push(String(texto));
  let politica = null;
  let erro = null;
  try {
    politica = await handler(evento, { awsRequestId: "req-teste-1" });
  } catch (e) {
    erro = e;
  } finally {
    console.log = original;
  }
  const logs = linhas.map((l) => JSON.parse(l));
  return { politica, erro, logs, bruto: linhas.join("\n") };
}

const evToken = (token, arn = ARN_TEL) => ({ type: "TOKEN", methodArn: arn, authorizationToken: `Bearer ${token}` });
const evRequest = (token, appCheck, arn = ARN_TEL) => ({
  type: "REQUEST",
  methodArn: arn,
  headers: { AUTHORIZATION: `Bearer ${token}`, ...(appCheck === undefined ? {} : { "X-Firebase-AppCheck": appCheck }) },
});
const eventos = (r) => r.logs.map((l) => l.event_name);
const efeito = (r) => r.politica?.policyDocument?.Statement?.[0]?.Effect;
const recurso = (r) => r.politica?.policyDocument?.Statement?.[0]?.Resource;

function recusado401(r, motivo) {
  assert.equal(r.politica, null);
  assert.equal(r.erro?.message, "Unauthorized");
  const linha = r.logs.find((l) => l.event_name === "authorizer_token_rejected");
  assert.ok(linha, "faltou o log authorizer_token_rejected");
  assert.equal(linha.level, "WARN");
  if (motivo) assert.equal(linha.reason, motivo);
  assert.ok(!eventos(r).includes("authorizer_dependency_unavailable"));
}

function indisponivel500(r, motivo) {
  assert.equal(r.politica, null);
  assert.equal(r.erro?.message, "AuthorizerUnavailable");
  assert.notEqual(r.erro?.message, "Unauthorized");
  const linha = r.logs.find((l) => l.event_name === "authorizer_dependency_unavailable");
  assert.ok(linha, "faltou o log authorizer_dependency_unavailable");
  assert.equal(linha.level, "ERROR");
  if (motivo) assert.equal(linha.reason, motivo);
  assert.ok(!eventos(r).includes("authorizer_token_rejected"));
}

// ======================================================================================
// TA-21: token valido
// ======================================================================================
test("titular valido (evento TOKEN): Allow no estagio inteiro, contexto completo", async () => {
  const handler = await carregar();
  const r = await chamar(handler, evToken(assinar(claimsDono())));
  assert.equal(r.erro, null);
  assert.equal(efeito(r), "Allow");
  assert.equal(recurso(r), `${ARN_BASE}/*/*`);
  assert.equal(r.politica.principalId, UID_DONO);
  assert.deepEqual(r.politica.context, {
    uid: UID_DONO,
    auth_mode: "firebase_jwt",
    issuer: `https://securetoken.google.com/${PROJETO}`,
    demo_sid: "",
    demo_device_id: "",
    is_demo: "false",
    appcheck: "unavailable", // evento TOKEN nao traz cabecalhos
  });
  assert.ok(eventos(r).includes("authorizer_token_verified"));
});

test("titular valido (evento REQUEST): cabecalho sem diferenciar maiusculas, sem prefixo Bearer tambem", async () => {
  const handler = await carregar();
  const r = await chamar(handler, evRequest(assinar(claimsDono())));
  assert.equal(efeito(r), "Allow");
  assert.equal(r.politica.context.appcheck, "missing");
  const semBearer = await chamar(handler, { type: "TOKEN", methodArn: ARN_TEL, authorizationToken: assinar(claimsDono()) });
  assert.equal(efeito(semBearer), "Allow");
});

test("token assinado pela segunda chave do conjunto tambem vale (troca de chaves do Google)", async () => {
  const handler = await carregar();
  const r = await chamar(handler, evToken(assinar(claimsDono(), { chave: CHAVE_B })));
  assert.equal(efeito(r), "Allow");
});

test("convidado valido: Allow com demo_sid e demo_device_id no contexto", async () => {
  const handler = await carregar();
  const r = await chamar(handler, evToken(assinar(claimsDemo())));
  assert.equal(efeito(r), "Allow");
  assert.equal(r.politica.principalId, UID_DEMO);
  assert.equal(r.politica.context.is_demo, "true");
  assert.equal(r.politica.context.demo_sid, "sessao-demo-0001");
  assert.equal(r.politica.context.demo_device_id, "ESP32-TESTE-0001");
});

test("e-mail do titular com maiusculas e espacos na lista e no token", async () => {
  const handler = await carregar({ ALLOWED_OWNER_EMAILS: ` Outro@Example.com , ${DONO.toUpperCase()} ` });
  const r = await chamar(handler, evToken(assinar(claimsDono({ email: " Titular@Example.com " }))));
  assert.equal(efeito(r), "Allow");
});

// ======================================================================================
// TA-21: token com defeito -> Unauthorized (401), nunca politica
// ======================================================================================
test("token vencido", async () => {
  const handler = await carregar();
  const t = agora();
  const r = await chamar(handler, evToken(assinar(claimsDono({ iat: t - 7200, exp: t - 3600 }))));
  recusado401(r, "ERR_JWT_EXPIRED:exp");
});

test("`aud` de outro projeto", async () => {
  const handler = await carregar();
  recusado401(await chamar(handler, evToken(assinar(claimsDono({ aud: "outro-projeto" })))), "ERR_JWT_CLAIM_VALIDATION_FAILED:aud");
});

test("`iss` de outro emissor", async () => {
  const handler = await carregar();
  const r = await chamar(handler, evToken(assinar(claimsDono({ iss: "https://securetoken.google.com/outro-projeto" }))));
  recusado401(r, "ERR_JWT_CLAIM_VALIDATION_FAILED:iss");
});

test("algoritmo trocado para HS256 usando a chave publica como segredo (confusao de algoritmo)", async () => {
  const handler = await carregar();
  const corpo = `${b64u({ alg: "HS256", typ: "JWT", kid: CHAVE_A.kid })}.${b64u(claimsDono())}`;
  const segredo = JSON.stringify(CHAVE_A.jwk);
  const token = `${corpo}.${createHmac("sha256", segredo).update(corpo).digest("base64url")}`;
  recusado401(await chamar(handler, evToken(token)), "ERR_JOSE_ALG_NOT_ALLOWED");
});

test("algoritmo `none` (token sem assinatura)", async () => {
  const handler = await carregar();
  const token = `${b64u({ alg: "none", typ: "JWT" })}.${b64u(claimsDono())}.${b64u("sem-assinatura-alguma")}`;
  recusado401(await chamar(handler, evToken(token)), "ERR_JOSE_ALG_NOT_ALLOWED");
});

test("sem `kid` e o conjunto tem duas chaves", async () => {
  const handler = await carregar();
  const r = await chamar(handler, evToken(assinar(claimsDono(), { cabecalho: { kid: undefined } })));
  recusado401(r, "ERR_JWKS_MULTIPLE_MATCHING_KEYS");
});

test("`kid` desconhecido (chave inventada)", async () => {
  const handler = await carregar();
  const r = await chamar(handler, evToken(assinar(claimsDono(), { chave: novaChave("chave-inventada") })));
  recusado401(r, "ERR_JWKS_NO_MATCHING_KEY");
});

test("assinatura de outra chave com o mesmo `kid`", async () => {
  const handler = await carregar();
  const r = await chamar(handler, evToken(assinar(claimsDono(), { chave: CHAVE_INTRUSA })));
  recusado401(r, "ERR_JWS_SIGNATURE_VERIFICATION_FAILED");
});

test("corpo adulterado depois da assinatura", async () => {
  const handler = await carregar();
  const partes = assinar(claimsDono({ email: "estranho@example.invalid" })).split(".");
  partes[1] = b64u(claimsDono());
  recusado401(await chamar(handler, evToken(partes.join("."))), "ERR_JWS_SIGNATURE_VERIFICATION_FAILED");
});

test("tres pedacos que nao sao um JWT", async () => {
  const handler = await carregar();
  const r = await chamar(handler, evToken(`${"a".repeat(20)}.${"b".repeat(20)}.${"c".repeat(20)}`));
  recusado401(r);
});

test("vazio, grande demais, com espaco ou sem tres pedacos", async () => {
  const handler = await carregar();
  for (const bruto of ["", "Bearer ", `Bearer ${"x".repeat(5000)}`, "Bearer abc def.ghi.jkl-mnopqrstuvwxyz0123456789", "Bearer so-um-pedaco-comprido-0123456789abcdef"]) {
    const r = await chamar(handler, { type: "TOKEN", methodArn: ARN_TEL, authorizationToken: bruto });
    recusado401(r);
    assert.deepEqual(rede.chamadas, [], "token malformado nao pode gastar uma busca de chaves");
  }
});

test("evento sem methodArn ou sem cabecalho de autorizacao", async () => {
  const handler = await carregar();
  recusado401(await chamar(handler, { type: "TOKEN", authorizationToken: `Bearer ${assinar(claimsDono())}` }));
  recusado401(await chamar(handler, { type: "REQUEST", methodArn: ARN_TEL, headers: {} }));
  recusado401(await chamar(handler, { type: "REQUEST", methodArn: ARN_TEL }));
  recusado401(await chamar(handler, { type: "TOKEN", methodArn: ARN_TEL, authorizationToken: 12345 }));
});

test("sem `exp` ou sem `iat`", async () => {
  const handler = await carregar();
  recusado401(await chamar(handler, evToken(assinar(claimsDono({ iat: undefined })))));
  recusado401(await chamar(handler, evToken(assinar(claimsDono({ exp: undefined })))));
});

test("UID ausente, reservado ou longo demais", async () => {
  const handler = await carregar();
  for (const uid of [undefined, "", "user", "demo-pass-claim", "u".repeat(129)]) {
    const r = await chamar(handler, evToken(assinar(claimsDono({ user_id: uid, sub: uid }))));
    recusado401(r);
  }
});

test("conta do Google que nao e a do titular, ou e-mail nao verificado", async () => {
  const handler = await carregar();
  const estranho = await chamar(handler, evToken(assinar(claimsDono({ email: "estranho@example.invalid" }))));
  recusado401(estranho);
  assert.ok(eventos(estranho).includes("authorizer_untrusted_operator_blocked"));
  const semEmail = await chamar(handler, evToken(assinar(claimsDono({ email: undefined }))));
  recusado401(semEmail);
  for (const verificado of [false, "true", 1, undefined]) {
    const r = await chamar(handler, evToken(assinar(claimsDono({ email_verified: verificado }))));
    recusado401(r);
    assert.ok(eventos(r).includes("authorizer_owner_email_unverified"));
  }
});

test("convidado sem demo_sid ou sem demo_device_id; `is_demo` como texto nao vale como convidado", async () => {
  const handler = await carregar();
  recusado401(await chamar(handler, evToken(assinar(claimsDemo({ demo_sid: undefined })))));
  recusado401(await chamar(handler, evToken(assinar(claimsDemo({ demo_device_id: "   " })))));
  const texto = await chamar(handler, evToken(assinar(claimsDemo({ is_demo: "true" }))));
  recusado401(texto);
  assert.ok(eventos(texto).includes("authorizer_untrusted_operator_blocked"));
});

// ======================================================================================
// Passe de uso unico (legado)
// ======================================================================================
test("passe AGRO-XXXX-XXXX: Allow so no POST /command, e so naquele recurso", async () => {
  const handler = await carregar();
  const ok = await chamar(handler, { type: "TOKEN", methodArn: ARN_CMD, authorizationToken: "agro-7k9m-x4p2" });
  assert.equal(efeito(ok), "Allow");
  assert.equal(recurso(ok), ARN_CMD);
  assert.equal(ok.politica.principalId, "demo-pass-claim");
  assert.equal(ok.politica.context.auth_mode, "demo_pass_claim");
  assert.deepEqual(rede.chamadas, []);
  const outraRota = await chamar(handler, { type: "TOKEN", methodArn: ARN_TEL, authorizationToken: "AGRO-7K9M-X4P2" });
  recusado401(outraRota);
  assert.ok(eventos(outraRota).includes("authorizer_demo_pass_invalid_route"));
});

test("passe com ACCEPT_DEMO_PASS_ON_COMMAND=false: recusado em qualquer rota", async () => {
  const handler = await carregar({ ACCEPT_DEMO_PASS_ON_COMMAND: " FALSE " });
  const r = await chamar(handler, { type: "TOKEN", methodArn: ARN_CMD, authorizationToken: "AGRO-7K9M-X4P2" });
  recusado401(r);
  assert.ok(eventos(r).includes("authorizer_demo_pass_legacy_disabled"));
});

// ======================================================================================
// AUTH-JWKS-ERR-01: chaves do Google indisponiveis
// ======================================================================================
for (const [modo, motivo] of [
  ["fora", "firebase_auth_keys:TypeError"],
  ["prazo", "firebase_auth_keys:ERR_JWKS_TIMEOUT"],
  ["http500", "firebase_auth_keys:ERR_JOSE_GENERIC"],
  ["nao_json", "firebase_auth_keys:ERR_JOSE_GENERIC"],
  ["malformado", "firebase_auth_keys:ERR_JWKS_INVALID"],
]) {
  test(`chaves do Firebase Auth indisponiveis (${modo}): erro proprio, nao Unauthorized`, async () => {
    const handler = await carregar();
    rede.auth = modo;
    indisponivel500(await chamar(handler, evToken(assinar(claimsDono()))), motivo);
  });
}

test("depois que as chaves voltam, a chamada seguinte passa", async () => {
  const handler = await carregar();
  rede.auth = "fora";
  indisponivel500(await chamar(handler, evToken(assinar(claimsDono()))));
  rede.auth = "ok";
  assert.equal(efeito(await chamar(handler, evToken(assinar(claimsDono())))), "Allow");
});

test("token falso com as chaves fora do ar tambem nao e autorizado", async () => {
  const handler = await carregar();
  rede.auth = "fora";
  const r = await chamar(handler, evToken(assinar(claimsDono(), { chave: CHAVE_INTRUSA })));
  assert.equal(r.politica, null);
  assert.ok(r.erro);
});

test("funcao sem FIREBASE_PROJECT_ID: erro de configuracao (500), nao 401", async () => {
  const handler = await carregar({ FIREBASE_PROJECT_ID: undefined });
  const r = await chamar(handler, evToken(assinar(claimsDono())));
  indisponivel500(r, "config:firebase_project_id");
  assert.ok(eventos(r).includes("authorizer_missing_project_id"));
});

test("erro inesperado do proprio codigo: log proprio e nenhuma autorizacao", async () => {
  const handler = await carregar();
  const evento = {
    type: "REQUEST",
    methodArn: ARN_TEL,
    get headers() {
      throw new RangeError("defeito simulado com dado sensivel-9f8e7d");
    },
  };
  const r = await chamar(handler, evento);
  assert.equal(r.politica, null);
  assert.equal(r.erro?.message, "AuthorizerError");
  const linha = r.logs.find((l) => l.event_name === "authorizer_internal_error");
  assert.equal(linha.level, "ERROR");
  assert.equal(linha.reason, "RangeError");
  assert.ok(!r.bruto.includes("sensivel-9f8e7d"), "o texto do erro nao pode ir para o log");
});

// ======================================================================================
// App Check
// ======================================================================================
test("App Check valido: contexto `valid`", async () => {
  const handler = await carregar();
  const r = await chamar(handler, evRequest(assinar(claimsDono()), tokenAppCheck()));
  assert.equal(efeito(r), "Allow");
  assert.equal(r.politica.context.appcheck, "valid");
  const linha = r.logs.find((l) => l.event_name === "authorizer_appcheck");
  assert.equal(linha.level, "INFO");
  assert.equal(linha.route, "GET/telemetry");
});

test("modo log: atestado ausente, invalido ou de outro aplicativo so registra", async () => {
  const handler = await carregar();
  const casos = [
    [undefined, "missing"],
    ["isto-nao-e-um-jwt", "invalid"],
    [tokenAppCheck({ sub: "1:123456789012:web:aplicativodeoutro" }), "invalid"],
    [tokenAppCheck({ exp: agora() - 60, iat: agora() - 3600 }), "invalid"],
    [tokenAppCheck({}, { cabecalho: { typ: "at+jwt" } }), "invalid"],
  ];
  for (const [atestado, esperado] of casos) {
    const r = await chamar(handler, evRequest(assinar(claimsDono()), atestado));
    assert.equal(efeito(r), "Allow");
    assert.equal(r.politica.context.appcheck, esperado);
    assert.equal(r.logs.find((l) => l.event_name === "authorizer_appcheck").level, "WARN");
  }
});

test("modo log sem numero do projeto ou sem aplicativos configurados: `invalid` com motivo config_missing", async () => {
  const handler = await carregar({ APPCHECK_APP_IDS: "" });
  const r = await chamar(handler, evRequest(assinar(claimsDono()), tokenAppCheck()));
  assert.equal(efeito(r), "Allow");
  assert.equal(r.logs.find((l) => l.event_name === "authorizer_appcheck").reason, "config_missing");
});

test("modo enforce: sem atestado valido a resposta e Deny so naquele recurso", async () => {
  const handler = await carregar({ APPCHECK_MODE: "enforce" });
  const semAtestado = await chamar(handler, evRequest(assinar(claimsDono())));
  assert.equal(semAtestado.erro, null);
  assert.equal(efeito(semAtestado), "Deny");
  assert.equal(recurso(semAtestado), ARN_TEL);
  assert.deepEqual(semAtestado.politica.context, { appcheck: "missing" });
  const comAtestado = await chamar(handler, evRequest(assinar(claimsDono()), tokenAppCheck()));
  assert.equal(efeito(comAtestado), "Allow");
  const eventoToken = await chamar(handler, evToken(assinar(claimsDono())));
  assert.equal(efeito(eventoToken), "Deny");
});

test("modo enforce com as chaves do App Check fora do ar: erro (500), nao uma politica Deny que ficaria em cache", async () => {
  const handler = await carregar({ APPCHECK_MODE: "enforce" });
  rede.app = "fora";
  const r = await chamar(handler, evRequest(assinar(claimsDono()), tokenAppCheck()));
  indisponivel500(r, "app_check_keys:keys_unavailable:TypeError");
});

test("modo log com as chaves do App Check fora do ar: passa, com `unavailable`", async () => {
  const handler = await carregar();
  rede.app = "prazo";
  const r = await chamar(handler, evRequest(assinar(claimsDono()), tokenAppCheck()));
  assert.equal(efeito(r), "Allow");
  assert.equal(r.politica.context.appcheck, "unavailable");
  assert.equal(r.logs.find((l) => l.event_name === "authorizer_appcheck").reason, "keys_unavailable:ERR_JWKS_TIMEOUT");
});

test("modo off nao busca chave do App Check; modo desconhecido vira log", async () => {
  const desligado = await carregar({ APPCHECK_MODE: "off" });
  const r = await chamar(desligado, evRequest(assinar(claimsDono()), tokenAppCheck()));
  assert.equal(r.politica.context.appcheck, "off");
  assert.deepEqual(rede.chamadas, ["auth"]);
  const estranho = await carregar({ APPCHECK_MODE: "qualquer-coisa" });
  const r2 = await chamar(estranho, evRequest(assinar(claimsDono())));
  assert.equal(efeito(r2), "Allow");
  assert.equal(r2.logs.find((l) => l.event_name === "authorizer_appcheck").mode, "log");
});

test("o atestado so e conferido depois do token de identidade (token invalido nao gasta a busca)", async () => {
  const handler = await carregar();
  const r = await chamar(handler, evRequest(assinar(claimsDono({ aud: "outro-projeto" })), tokenAppCheck()));
  recusado401(r);
  assert.deepEqual(rede.chamadas, ["auth"]);
});

// ======================================================================================
// LOG-MIN-01 e LOG-DETAIL-01
// ======================================================================================
test("nenhum log leva UID inteiro, e-mail, token, conta ou ID da API", async () => {
  const handler = await carregar();
  const token = assinar(claimsDono());
  const atestado = tokenAppCheck();
  const tudo = [];
  const hashDono = createHash("sha256").update(UID_DONO).digest("hex").slice(0, 12);
  const casos = [
    evToken(token),
    evRequest(token, atestado),
    evRequest(token, "isto-nao-e-um-jwt"),
    evToken(assinar(claimsDemo())),
    evToken(assinar(claimsDemo({ demo_sid: undefined }))),
    evToken(assinar(claimsDono({ email: "estranho@example.invalid" }))),
    evToken(assinar(claimsDono({ email_verified: false }))),
    evToken(assinar(claimsDono({ exp: agora() - 100, iat: agora() - 200 }))),
    { type: "TOKEN", methodArn: ARN_TEL, authorizationToken: "AGRO-7K9M-X4P2" },
    { type: "TOKEN", methodArn: ARN_CMD, authorizationToken: "AGRO-7K9M-X4P2" },
  ];
  for (const evento of casos) {
    const r = await chamar(handler, evento);
    tudo.push(r.bruto);
    for (const linha of r.logs) {
      assert.equal(linha.component, "FirebaseAuthorizer");
      assert.equal(linha.fw_backend, "v5.34.0");
      assert.equal(linha.user_id, undefined);
      assert.equal(linha.method_arn, undefined);
    }
  }
  rede.auth = "fora";
  const semChave = await carregar();
  rede.auth = "fora";
  tudo.push((await chamar(semChave, evToken(token))).bruto);
  const texto = tudo.join("\n");
  for (const proibido of [UID_DONO, UID_DEMO, DONO, "estranho@example.invalid", CONTA_FALSA, "apiteste01", "arn:aws", token, atestado, token.split(".")[2], "AGRO-7K9M-X4P2", "googleapis"]) {
    assert.ok(!texto.includes(proibido), `apareceu no log: ${proibido.slice(0, 24)}`);
  }
  assert.ok(texto.includes(`"uid8":"${UID_DONO.slice(0, 8)}"`));
  assert.ok(texto.includes(`"uid_hash":"${hashDono}"`));
  assert.ok(texto.includes('"route":"GET/telemetry"'));
});

test("o codigo nao tem mais `user_id:` nem `method_arn:` em chamada de log", () => {
  const semComentarios = FONTE.replace(/\/\*[\s\S]*?\*\//g, "").replace(/^\s*\/\/.*$/gm, "");
  assert.ok(!/\buser_id:\s/.test(semComentarios));
  assert.ok(!/\bmethod_arn:\s/.test(semComentarios));
  assert.ok(!/String\(err\?\.message/.test(semComentarios), "texto livre de erro nao vai para o log");
});

// ======================================================================================
// Aquecimento
// ======================================================================================
test("aquecimento: responde ok com a versao e recarrega os dois conjuntos de chaves", async () => {
  const handler = await carregar();
  const r = await chamar(handler, { agrosmart_warmup: true });
  assert.equal(r.erro, null);
  assert.equal(r.politica.warmup, "ok");
  assert.equal(r.politica.version, "5.34.0");
  assert.equal(r.politica.jwks_falhas, 0);
  assert.deepEqual([...rede.chamadas].sort(), ["app", "auth"]);
  assert.equal(r.politica.policyDocument, undefined);
});

test("aquecimento com as chaves fora do ar: responde ok, conta as falhas e avisa", async () => {
  const handler = await carregar();
  rede.auth = "fora";
  rede.app = "http500";
  const r = await chamar(handler, { agrosmart_warmup: true });
  assert.equal(r.politica.warmup, "ok");
  assert.equal(r.politica.jwks_falhas, 2);
  assert.ok(eventos(r).includes("warmup_jwks_reload_failed"));
});

test("a chave de aquecimento so vale como `true` no nivel mais alto; nunca autoriza", async () => {
  const handler = await carregar();
  for (const evento of [
    { agrosmart_warmup: "true", type: "TOKEN", methodArn: ARN_TEL, authorizationToken: "Bearer x" },
    { agrosmart_warmup: 1, type: "TOKEN", methodArn: ARN_TEL },
    { headers: { agrosmart_warmup: true }, type: "REQUEST", methodArn: ARN_TEL },
    { queryStringParameters: { agrosmart_warmup: true }, type: "REQUEST", methodArn: ARN_TEL, headers: {} },
  ]) {
    recusado401(await chamar(handler, evento));
  }
  for (const evento of [null, undefined, [], [{ agrosmart_warmup: true }], "texto"]) {
    const r = await chamar(handler, evento);
    assert.equal(r.politica, null);
    assert.equal(r.erro?.message, "Unauthorized");
  }
});

// ======================================================================================
// AUTH-DEP-01 e versao (VER-01)
// ======================================================================================
test("versao igual no cabecalho, no codigo, no package.json e no lock; jose fixada com integridade", () => {
  const pacote = JSON.parse(readFileSync(path.join(PASTA, "package.json"), "utf8"));
  const trava = JSON.parse(readFileSync(path.join(PASTA, "package-lock.json"), "utf8"));
  assert.match(FONTE, /^ \* VERSAO: v5\.34\.0 /m);
  assert.match(FONTE, /^const VERSION = "5\.34\.0";$/m);
  assert.equal(pacote.version, "5.34.0");
  assert.equal(trava.version, "5.34.0");
  assert.equal(trava.packages[""].version, "5.34.0");
  assert.deepEqual(Object.keys(pacote.dependencies), ["jose"]);
  assert.match(pacote.dependencies.jose, /^\d+\.\d+\.\d+$/, "versao exata, sem ^ nem ~");
  assert.equal(pacote.devDependencies, undefined);
  const jose = trava.packages["node_modules/jose"];
  assert.equal(jose.version, pacote.dependencies.jose);
  assert.match(jose.integrity, /^sha512-[A-Za-z0-9+/]{86}==$/);
  assert.match(jose.resolved, /^https:\/\/registry\.npmjs\.org\/jose\/-\/jose-\d+\.\d+\.\d+\.tgz$/);
  assert.deepEqual(Object.keys(trava.packages).sort(), ["", "node_modules/jose"], "nenhuma dependencia indireta");
  const instalada = JSON.parse(readFileSync(path.join(PASTA, "node_modules", "jose", "package.json"), "utf8"));
  assert.equal(instalada.version, jose.version, "rode npm ci na pasta do autorizador");
});
