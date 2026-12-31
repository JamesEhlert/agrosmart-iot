/**
 * =====================================================================================
 * ARQUIVO: backend/LambdasFuncs/AgroSmart_Firebase_Authorizer/AgroSmart_Firebase_Authorizer.mjs
 * PROJETO: AgroSmart Precision System (AgroSmart Precision IoT V5)
 * RESPONSAVEL PELA ALTERACAO: Auditoria das Lambdas de 23/12/2026 (pacote 3j do backlog)
 * DATA DE CRIACAO: 2026-02-18 05:30
 * ULTIMA ATT: 2026-12-25T04:32:00Z (UTC)
 * VERSAO: v5.34.0 (chaves do Google fora do ar nao viram "token invalido"; log sem UID inteiro)
 * =====================================================================================
 * PROPÓSITO ARQUITETURAL:
 * Custom Authorizer do Amazon API Gateway (ES Module compatível com Node.js 20 e 22)
 * responsável por:
 *   1. Validar criptograficamente os tokens JWT (Firebase ID Token RS256 via JWKS);
 *   2. Bloquear na borda (0ms de custo nas Lambdas de negócio) qualquer token JWT que
 *      não pertença ao Operador Titular (`ALLOWED_OWNER_EMAILS` com `email_verified === true`)
 *      ou a uma sessão ativa Zero-Credential (`is_demo === true` com `demo_sid` e
 *      `demo_device_id` presentes);
 *   3. Controlar o trânsito legado de códigos de convite de uso único (`AGRO-XXXX-XXXX`)
 *      em `POST /command` via flag `ACCEPT_DEMO_PASS_ON_COMMAND` (padrão `"true"`),
 *      permitindo desativação controlada após migração do web app para `POST /demo/claim`.
 *
 * CHANGELOG v5.34.0 (2026-12-25, auditoria das Lambdas):
 * - AUTH-JWKS-ERR-01: falha ao BUSCAR as chaves publicas do Google (rede, prazo, resposta
 *   invalida) deixa de ser tratada como token invalido. Token com defeito continua saindo
 *   como `Unauthorized` (401, "entre de novo"); chave indisponivel sai como outro erro
 *   (o API Gateway devolve 500, "tente de novo") e registra `authorizer_dependency_unavailable`
 *   em nivel ERROR. Em nenhum dos dois casos a chamada e autorizada.
 * - O mesmo para o App Check: chave indisponivel vira status `unavailable` (antes `invalid`);
 *   no modo `enforce` isso nao gera mais uma politica Deny (que o API Gateway guardaria em
 *   cache e bloquearia o usuario por minutos por causa de uma falha passageira).
 * - Funcao sem `FIREBASE_PROJECT_ID` (configuracao quebrada) tambem responde 500, nao 401.
 * - Erro inesperado do proprio codigo vira `authorizer_internal_error` (ERROR, so o nome da
 *   classe do erro) em vez de se disfarcar de token recusado.
 * - LOG-MIN-01 / LOG-DETAIL-01: o log nao leva mais o UID inteiro (`uid8` + `uid_hash`, igual
 *   a SendCommand e a GetTelemetry) nem o `method_arn` (conta e ID da API); vai so a rota
 *   curta (`route`). O motivo da recusa vai como codigo (`reason`), nunca como texto livre.
 * - O aquecimento devolve `version`. O cabecalho dizia 5.32.0 com o codigo ja na 5.33.0 (VER-01).
 * - AUTH-DEP-01: `package.json` e `package-lock.json` ao lado deste arquivo fixam a versao da
 *   biblioteca `jose`; o pacote de deploy e montado a partir deles (tools/aws).
 *
 * CHANGELOG v5.33.0 (2026-11-23): aquecimento (`{"agrosmart_warmup": true}`), ver o fim do arquivo.
 *
 * CHANGELOG v5.32.0 (2026-11-23, Fase 2C.2):
 * - Aceita eventos TOKEN (legado) e REQUEST. No tipo REQUEST le os cabecalhos
 *   `Authorization` e `X-Firebase-AppCheck` sem diferenciar maiusculas/minusculas.
 * - Valida o token do Firebase App Check (RS256 via JWKS oficial, iss do projeto,
 *   aud `projects/<numero>`, `sub` na lista APPCHECK_APP_IDS, `typ` JWT, expiracao).
 * - APPCHECK_MODE: `off` (nao verifica), `log` (padrao: so registra) ou `enforce`
 *   (recusa com Deny/403 quando o atestado nao e valido). Valor invalido => `log`.
 * - Log `authorizer_appcheck` com status/motivo; o token NUNCA e registrado.
 * - O contexto repassado as Lambdas ganha `appcheck` (valid|missing|invalid|off|unavailable).
 *
 * CHANGELOG v5.31.0 (2026-11-22):
 * - Fase 1C: Adiciona env `ACCEPT_DEMO_PASS_ON_COMMAND` (padrão `"true"`; apenas
 *   `"false"` case-insensitive ignorando espaços desliga). Quando desligada, qualquer
 *   passe `AGRO-XXXX-XXXX` em qualquer rota lança `Error("Unauthorized")` e registra
 *   o evento `authorizer_demo_pass_legacy_disabled`.
 *
 * CHANGELOG v5.28.2 (2026-11-17):
 * - Correção P-2: Exige explicitamente `payload.email_verified === true` para tokens
 *   de Operador Titular, emitindo log `authorizer_owner_email_unverified` em caso de
 *   rejeição, em total paridade com `isTrustedOwnerAccount()` do `firestore.rules` v5.28.2.
 * =====================================================================================
 */

import { createHash } from "node:crypto";
import { createRemoteJWKSet, jwtVerify } from "jose";

const VERSION = "5.34.0";

const PROJECT_ID = (process.env.FIREBASE_PROJECT_ID || "").trim();
const ISSUER = PROJECT_ID ? `https://securetoken.google.com/${PROJECT_ID}` : null;

const DEFAULT_OWNER_EMAILS = "owner@example.com";
const ALLOWED_OWNER_EMAILS = new Set(
  (process.env.ALLOWED_OWNER_EMAILS || DEFAULT_OWNER_EMAILS)
    .split(",")
    .map((e) => e.trim().toLowerCase())
    .filter(Boolean)
);

// Flag de transição da Fase 1C: apenas "false" (case-insensitive, ignorando espaços) desliga
const ACCEPT_DEMO_PASS_ON_COMMAND =
  String(process.env.ACCEPT_DEMO_PASS_ON_COMMAND ?? "true").trim().toLowerCase() !== "false";

// Formato estrito do Passe de Uso Único (ex.: AGRO-7K9M-X4P2)
const DEMO_INVITE_PASS_RE = /^AGRO-[2-9A-HJ-NP-Z]{4}-[2-9A-HJ-NP-Z]{4}$/;

// Endpoint oficial JWKS (JSON Web Key Set) do Google para tokens do Firebase Auth
const JWKS_URL = new URL(
  "https://www.googleapis.com/service_accounts/v1/jwk/securetoken@system.gserviceaccount.com"
);
const JWKS = createRemoteJWKSet(JWKS_URL, {
  timeoutDuration: 3000,
  cooldownDuration: 30000,
});

// ---------------------------------------------------------------------------------
// Firebase App Check (Fase 2C): atestado de que a chamada vem do web app oficial
// ---------------------------------------------------------------------------------
const APPCHECK_MODES = new Set(["off", "log", "enforce"]);
const APPCHECK_MODE_RAW = String(process.env.APPCHECK_MODE ?? "log").trim().toLowerCase();
const APPCHECK_MODE = APPCHECK_MODES.has(APPCHECK_MODE_RAW) ? APPCHECK_MODE_RAW : "log";
const APPCHECK_PROJECT_NUMBER = String(process.env.APPCHECK_PROJECT_NUMBER ?? "").trim();
const APPCHECK_APP_IDS = new Set(
  String(process.env.APPCHECK_APP_IDS ?? "")
    .split(",")
    .map((s) => s.trim())
    .filter(Boolean)
);
const APPCHECK_JWKS = createRemoteJWKSet(
  new URL("https://firebaseappcheck.googleapis.com/v1/jwks"),
  {
    timeoutDuration: 3000,
    cooldownDuration: 30000,
    cacheMaxAge: 6 * 60 * 60 * 1000,
  }
);

/**
 * Emite log estruturado em JSON de linha única para o Amazon CloudWatch.
 */
function logJson(level, eventName, fields = {}) {
  const payload = {
    level,
    component: "FirebaseAuthorizer",
    fw_backend: `v${VERSION}`,
    event_name: eventName,
    ts: new Date().toISOString(),
    ...fields,
  };
  console.log(JSON.stringify(payload));
}

// ---------------------------------------------------------------------------------
// v5.34.0 — LOG-MIN-01: o UID nunca vai inteiro para o log.
// `uid8` = 8 primeiros caracteres (o titular reconhece "sou eu"); `uid_hash` = SHA-256
// truncado em 12 hex, o mesmo pseudonimo usado pela SendCommand e pela GetTelemetry,
// para correlacionar as linhas das tres funcoes sem o UID.
// ---------------------------------------------------------------------------------
function uidFields(uid) {
  const clean = String(uid ?? "").trim();
  return {
    uid8: clean.slice(0, 8),
    uid_hash: createHash("sha256").update(clean, "utf8").digest("hex").slice(0, 12),
  };
}

// ---------------------------------------------------------------------------------
// v5.34.0 — AUTH-JWKS-ERR-01: tres saidas diferentes para a conferencia do token.
//   TokenRejected          -> o TOKEN tem defeito (vencido, assinatura, emissor...). 401.
//   DependencyUnavailable  -> nao deu para BUSCAR as chaves publicas do Google, ou a
//                             configuracao da funcao esta quebrada. 500.
//   qualquer outro erro    -> defeito do proprio codigo. 500, com log proprio.
// Nenhuma delas autoriza a chamada.
// ---------------------------------------------------------------------------------
class TokenRejected extends Error {
  constructor(reason = "rejected") {
    super("Unauthorized");
    this.name = "TokenRejected";
    this.reason = reason;
  }
}

class DependencyUnavailable extends Error {
  constructor(reason = "unknown") {
    super("AuthorizerUnavailable");
    this.name = "DependencyUnavailable";
    this.reason = reason;
  }
}

// Codigos da biblioteca `jose` que significam "este token nao serve". Tudo o que o dono do
// token controla (cabecalho, corpo, assinatura, `kid`) cai aqui e sai como 401.
const TOKEN_FAULT_CODES = new Set([
  "ERR_JWT_EXPIRED",
  "ERR_JWT_CLAIM_VALIDATION_FAILED",
  "ERR_JWT_INVALID",
  "ERR_JWS_INVALID",
  "ERR_JWS_SIGNATURE_VERIFICATION_FAILED",
  "ERR_JOSE_ALG_NOT_ALLOWED",
  "ERR_JOSE_NOT_SUPPORTED",
  "ERR_JWKS_NO_MATCHING_KEY",
  "ERR_JWKS_MULTIPLE_MATCHING_KEYS",
]);

function safeCode(value, fallback) {
  const text = typeof value === "string" && value ? value : fallback;
  return String(text).replace(/[^A-Za-z0-9_:.-]/g, "_").slice(0, 80);
}

/**
 * Separa "token com defeito" de "nao consegui buscar as chaves". Devolve so codigos
 * (nunca o texto do erro, que pode trazer endereco ou pedaco do token).
 */
function classifyVerifyError(err) {
  const code = typeof err?.code === "string" ? err.code : "";
  if (TOKEN_FAULT_CODES.has(code)) {
    const claim = typeof err?.claim === "string" ? `:${err.claim}` : "";
    return { kind: "token", reason: safeCode(`${code}${claim}`, "ERR_JWT_INVALID") };
  }
  // Prazo estourado (ERR_JWKS_TIMEOUT), resposta que nao e 200 ou nao e JSON (ERR_JOSE_GENERIC),
  // conjunto de chaves malformado (ERR_JWKS_INVALID) e falha de rede (TypeError do fetch).
  return { kind: "dependency", reason: safeCode(code || err?.name, "Error") };
}

/**
 * Confere o ID Token do Firebase. Lanca TokenRejected ou DependencyUnavailable.
 */
async function verifyFirebaseIdToken(token) {
  try {
    const { payload } = await jwtVerify(token, JWKS, {
      issuer: ISSUER,
      audience: PROJECT_ID,
      algorithms: ["RS256"],
      clockTolerance: 5,
    });
    return payload;
  } catch (err) {
    const verdict = classifyVerifyError(err);
    if (verdict.kind === "token") {
      throw new TokenRejected(verdict.reason);
    }
    throw new DependencyUnavailable(`firebase_auth_keys:${verdict.reason}`);
  }
}

/**
 * Constrói o documento de política IAM retornado ao Amazon API Gateway.
 */
function buildPolicy(effect, resourceArn, principalId, context = {}) {
  return {
    principalId,
    policyDocument: {
      Version: "2012-10-17",
      Statement: [
        {
          Action: "execute-api:Invoke",
          Effect: effect,
          Resource: resourceArn,
        },
      ],
    },
    context,
  };
}

/**
 * Normaliza o methodArn para liberar as rotas do mesmo estágio (ex.: prod/<recurso>/<metodo>)
 * para usuários autenticados com JWT válido.
 */
function resolveStageResourceArn(methodArn) {
  if (typeof methodArn !== "string" || !methodArn.trim()) {
    return null;
  }
  const parts = methodArn.split(":");
  if (parts.length < 6) {
    return methodArn;
  }
  const apiGatewayArnTmp = parts[5].split("/");
  if (apiGatewayArnTmp.length < 2) {
    return methodArn;
  }
  const apiId = apiGatewayArnTmp[0];
  const stage = apiGatewayArnTmp[1];
  const prefix = parts.slice(0, 5).join(":");
  return `${prefix}:${apiId}/${stage}/*/*`;
}

/**
 * Verifica se o methodArn corresponde estritamente à invocação de `POST /command`.
 */
function isPostCommandMethodArn(methodArn) {
  if (typeof methodArn !== "string" || !methodArn.trim()) {
    return false;
  }
  const parts = methodArn.split(":");
  if (parts.length < 6) {
    return false;
  }
  const arnPath = parts.slice(5).join(":");
  return /\/POST\/command$/i.test(arnPath);
}

/**
 * Verifica rapidamente se a string possui estrutura de 3 partes JWT (header.payload.signature)
 * sem espaços em branco.
 */
function hasValidJwtFormat(token) {
  if (!token || token.length < 32 || token.length > 4096 || /\s/.test(token)) {
    return false;
  }
  const segments = token.split(".");
  return (
    segments.length === 3 &&
    segments[0].length > 0 &&
    segments[1].length > 0 &&
    segments[2].length > 0
  );
}

/**
 * Le um cabecalho HTTP sem diferenciar maiusculas/minusculas (eventos REQUEST).
 */
function getHeaderCI(headers, wantedLower) {
  if (!headers || typeof headers !== "object") {
    return "";
  }
  for (const [key, value] of Object.entries(headers)) {
    if (typeof key === "string" && key.toLowerCase() === wantedLower && typeof value === "string") {
      return value;
    }
  }
  return "";
}

/**
 * Rota curta para log (ex.: "POST/command"), sem conta nem ID da API.
 */
function routeForLog(methodArn) {
  if (typeof methodArn !== "string") {
    return "";
  }
  const parts = methodArn.split(":");
  const path = parts.length >= 6 ? parts.slice(5).join(":") : "";
  const segs = path.split("/");
  return segs.length >= 4 ? segs.slice(2).join("/").slice(0, 80) : "";
}

/**
 * Verifica o token do Firebase App Check. Nunca lanca excecao; nunca registra o token.
 * Retorna { status: "valid"|"missing"|"invalid"|"off"|"unavailable", reason?, app?, keysUnavailable? }.
 */
async function verifyAppCheckToken(rawToken, headersAvailable) {
  if (APPCHECK_MODE === "off") {
    return { status: "off" };
  }
  if (!headersAvailable) {
    return { status: "unavailable", reason: "token_authorizer_sem_cabecalhos" };
  }
  const token = typeof rawToken === "string" ? rawToken.trim() : "";
  if (!token) {
    return { status: "missing" };
  }
  if (!hasValidJwtFormat(token)) {
    return { status: "invalid", reason: "malformed" };
  }
  if (!/^[0-9]{6,20}$/.test(APPCHECK_PROJECT_NUMBER) || APPCHECK_APP_IDS.size === 0) {
    return { status: "invalid", reason: "config_missing" };
  }
  try {
    const { payload } = await jwtVerify(token, APPCHECK_JWKS, {
      issuer: `https://firebaseappcheck.googleapis.com/${APPCHECK_PROJECT_NUMBER}`,
      audience: `projects/${APPCHECK_PROJECT_NUMBER}`,
      algorithms: ["RS256"],
      typ: "JWT",
      clockTolerance: 5,
      requiredClaims: ["exp", "iat", "sub"],
    });
    const appId = typeof payload.sub === "string" ? payload.sub : "";
    if (!APPCHECK_APP_IDS.has(appId)) {
      return { status: "invalid", reason: "app_not_allowed", app: appId.slice(-24) };
    }
    return { status: "valid", app: appId.slice(-24) };
  } catch (err) {
    const verdict = classifyVerifyError(err);
    if (verdict.kind === "token") {
      return { status: "invalid", reason: verdict.reason };
    }
    // v5.34.0: chave do App Check indisponivel nao e atestado invalido.
    return {
      status: "unavailable",
      reason: `keys_unavailable:${verdict.reason}`.slice(0, 80),
      keysUnavailable: true,
    };
  }
}

const agrosmartMainHandler = async (event, context) => {
  const startMs = performance.now();
  const requestId = context?.awsRequestId || "n/a";

  try {
    if (!PROJECT_ID || !ISSUER) {
      logJson("ERROR", "authorizer_missing_project_id", { request_id: requestId });
      throw new DependencyUnavailable("config:firebase_project_id");
    }

    const methodArn = event?.methodArn;
    if (typeof methodArn !== "string" || !methodArn.trim()) {
      logJson("WARN", "authorizer_missing_method_arn", { request_id: requestId });
      throw new TokenRejected();
    }

    const isRequestEvent = event?.type === "REQUEST";
    const rawAuth = isRequestEvent
      ? getHeaderCI(event?.headers, "authorization")
      : typeof event?.authorizationToken === "string"
        ? event.authorizationToken
        : "";
    const rawAppCheck = isRequestEvent ? getHeaderCI(event?.headers, "x-firebase-appcheck") : "";
    const token = rawAuth.toLowerCase().startsWith("bearer ")
      ? rawAuth.slice(7).trim()
      : rawAuth.trim();

    if (!token || token.length > 4096) {
      logJson("WARN", "authorizer_empty_or_oversized_token", {
        request_id: requestId,
      });
      throw new TokenRejected();
    }

    // 1. Fluxo Legado Zero-Credential de Resgate de Passe (controlado por ACCEPT_DEMO_PASS_ON_COMMAND)
    const upperCandidate = token.toUpperCase();
    if (DEMO_INVITE_PASS_RE.test(upperCandidate)) {
      if (!ACCEPT_DEMO_PASS_ON_COMMAND) {
        logJson("WARN", "authorizer_demo_pass_legacy_disabled", {
          request_id: requestId,
          route: routeForLog(methodArn),
        });
        throw new TokenRejected();
      }

      if (!isPostCommandMethodArn(methodArn)) {
        logJson("WARN", "authorizer_demo_pass_invalid_route", {
          request_id: requestId,
          route: routeForLog(methodArn),
        });
        throw new TokenRejected();
      }

      const elapsedMs = Math.round((performance.now() - startMs) * 100) / 100;
      logJson("INFO", "authorizer_demo_pass_claim_routed", {
        request_id: requestId,
        elapsed_ms: elapsedMs,
      });

      return buildPolicy("Allow", methodArn, "demo-pass-claim", {
        uid: "demo-pass-claim",
        auth_mode: "demo_pass_claim",
        issuer: "agrosmart-demo-pass",
      });
    }

    // 2. Fluxo Padrão JWT RS256 (Operador Titular e Usuário Teste via Custom Token)
    if (!hasValidJwtFormat(token)) {
      logJson("WARN", "authorizer_malformed_jwt_token", {
        request_id: requestId,
      });
      throw new TokenRejected();
    }

    const payload = await verifyFirebaseIdToken(token);

    if (typeof payload.exp !== "number" || typeof payload.iat !== "number") {
      logJson("WARN", "authorizer_missing_exp_or_iat", { request_id: requestId });
      throw new TokenRejected();
    }

    const rawUid = payload.user_id || payload.sub;
    const uid = typeof rawUid === "string" ? rawUid.trim() : "";

    if (!uid || uid === "user" || uid === "demo-pass-claim" || uid.length > 128) {
      logJson("WARN", "authorizer_invalid_uid_claim", { request_id: requestId });
      throw new TokenRejected();
    }

    const demoSid =
      typeof payload.demo_sid === "string" && payload.demo_sid.trim()
        ? payload.demo_sid.trim().slice(0, 64)
        : "";
    const demoDeviceId =
      typeof payload.demo_device_id === "string" && payload.demo_device_id.trim()
        ? payload.demo_device_id.trim().slice(0, 80)
        : "";
    const isDemoBool = payload.is_demo === true;
    const isDemoClaim = isDemoBool ? "true" : "false";
    const tokenEmail =
      typeof payload.email === "string" ? payload.email.trim().toLowerCase() : "";

    // 3. Guarda Zero-Trust de Identidade (v5.28.2 - Fix P-2):
    // - Se for token Demo, exige obrigatoriamente demo_sid e demo_device_id.
    // - Se for token de Operador, exige que o e-mail pertença à whitelist do proprietário
    //   e que o e-mail esteja criptograficamente verificado (email_verified === true).
    if (isDemoBool) {
      if (!demoSid || !demoDeviceId) {
        logJson("WARN", "authorizer_demo_jwt_missing_claims", {
          request_id: requestId,
          ...uidFields(uid),
          has_demo_sid: Boolean(demoSid),
          has_demo_device_id: Boolean(demoDeviceId),
        });
        throw new TokenRejected();
      }
    } else {
      if (!tokenEmail || !ALLOWED_OWNER_EMAILS.has(tokenEmail)) {
        logJson("WARN", "authorizer_untrusted_operator_blocked", {
          request_id: requestId,
          ...uidFields(uid),
        });
        throw new TokenRejected();
      }
      if (payload.email_verified !== true) {
        logJson("WARN", "authorizer_owner_email_unverified", {
          request_id: requestId,
          ...uidFields(uid),
        });
        throw new TokenRejected();
      }
    }

    // 4. Firebase App Check (Fase 2C): atestado de origem do web app oficial
    const appCheck = await verifyAppCheckToken(rawAppCheck, isRequestEvent);
    logJson(appCheck.status === "valid" || appCheck.status === "off" ? "INFO" : "WARN", "authorizer_appcheck", {
      request_id: requestId,
      mode: APPCHECK_MODE,
      status: appCheck.status,
      reason: appCheck.reason,
      app: appCheck.app,
      route: routeForLog(methodArn),
      is_demo_token: isDemoBool,
    });
    if (APPCHECK_MODE === "enforce" && appCheck.keysUnavailable) {
      // Falha passageira das chaves: erro (500, "tente de novo") em vez de uma politica Deny,
      // que o API Gateway guardaria em cache e seguraria o usuario por minutos.
      throw new DependencyUnavailable(`app_check_keys:${appCheck.reason}`);
    }
    if (APPCHECK_MODE === "enforce" && appCheck.status !== "valid") {
      logJson("WARN", "authorizer_appcheck_denied", {
        request_id: requestId,
        status: appCheck.status,
        reason: appCheck.reason,
        route: routeForLog(methodArn),
      });
      return buildPolicy("Deny", methodArn, uid, { appcheck: appCheck.status });
    }

    const resourceArn = resolveStageResourceArn(methodArn) || methodArn;
    const elapsedMs = Math.round((performance.now() - startMs) * 100) / 100;

    logJson("INFO", "authorizer_token_verified", {
      request_id: requestId,
      ...uidFields(uid),
      is_demo_token: isDemoBool,
      has_demo_sid: Boolean(demoSid),
      demo_device_id: demoDeviceId || undefined,
      appcheck: appCheck.status,
      event_type: isRequestEvent ? "REQUEST" : "TOKEN",
      elapsed_ms: elapsedMs,
    });

    return buildPolicy("Allow", resourceArn, uid, {
      uid: String(uid),
      auth_mode: "firebase_jwt",
      issuer: String(payload.iss || ""),
      demo_sid: demoSid,
      demo_device_id: demoDeviceId,
      is_demo: isDemoClaim,
      appcheck: appCheck.status,
    });
  } catch (err) {
    const elapsedMs = Math.round((performance.now() - startMs) * 100) / 100;
    if (err instanceof TokenRejected) {
      logJson("WARN", "authorizer_token_rejected", {
        request_id: requestId,
        error: "Unauthorized",
        reason: err.reason,
        elapsed_ms: elapsedMs,
      });
      // "Unauthorized" e o unico texto que faz o API Gateway responder 401.
      throw new Error("Unauthorized");
    }
    if (err instanceof DependencyUnavailable) {
      logJson("ERROR", "authorizer_dependency_unavailable", {
        request_id: requestId,
        reason: err.reason,
        elapsed_ms: elapsedMs,
      });
      // Qualquer outro texto: o API Gateway responde 500 e nao autoriza.
      throw new Error("AuthorizerUnavailable");
    }
    logJson("ERROR", "authorizer_internal_error", {
      request_id: requestId,
      reason: safeCode(err?.name, "Error"),
      elapsed_ms: elapsedMs,
    });
    throw new Error("AuthorizerError");
  }
};

// ---------------------------------------------------------------------------------
// v5.33.0 — Aquecimento (EventBridge Scheduler a cada 5 min), 2026-11-23.
// So reage a {"agrosmart_warmup": true} no NIVEL MAIS ALTO do evento. Eventos do
// API Gateway (TOKEN/REQUEST) nunca trazem essa chave: a internet nao chega aqui,
// e este caminho nao autoriza nada (so devolve {warmup:"ok"}).
// Mantem a Lambda ligada e as chaves (JWKS) do Firebase Auth e do App Check frescas.
// ---------------------------------------------------------------------------------
export const handler = async (event, context) => {
  if (event && typeof event === "object" && !Array.isArray(event) && event.agrosmart_warmup === true) {
    const t0 = performance.now();
    const sets = [JWKS, APPCHECK_JWKS];
    const res = await Promise.allSettled(sets.map((ks) => (ks.fresh ? Promise.resolve("fresh") : ks.reload())));
    const falhas = res.filter((r) => r.status === "rejected").length;
    if (falhas > 0) {
      logJson("WARN", "warmup_jwks_reload_failed", { falhas });
    }
    return { warmup: "ok", version: VERSION, jwks_falhas: falhas, ms: Math.round(performance.now() - t0) };
  }
  return agrosmartMainHandler(event, context);
};
