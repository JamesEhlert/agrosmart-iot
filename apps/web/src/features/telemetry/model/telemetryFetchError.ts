/**
 * ARQUIVO: src/features/telemetry/model/telemetryFetchError.ts
 * PROJETO: AgroSmart Precision IoT V5 — Web
 * VERSÃO: v5.87.0 (WEB-ERR-STATUS-01, auditoria do front de 21/12/2026)
 * PROPÓSITO: Dizer na tela POR QUE a busca das leituras falhou.
 *
 * Antes, sessão vencida (401), falta de permissão (403), limite de consultas (429) e nuvem fora
 * (5xx) mostravam a mesma faixa ("Confira a internet") e, na primeira carga, o topo dizia que a
 * ESTAÇÃO tinha atrasado. O `httpClient` já entrega o erro com o código; aqui ele vira texto.
 *
 * Regra pura, sem React e sem importar o `httpClient` (lê `statusCode` e `retryAfterSec` do
 * objeto). Nunca mostra a mensagem crua do servidor.
 */

export type TelemetryFetchErrorKind = 'session' | 'forbidden' | 'rate_limit' | 'server' | 'network';

export interface TelemetryFetchErrorView {
  kind: TelemetryFetchErrorKind;
  /** Título e frase do cartão "Agora na estação". */
  headline: string;
  detail: string;
  /** Frase da faixa vermelha logo abaixo. */
  banner: string;
  /** O que o botão da faixa faz. */
  action: 'relogin' | 'retry';
  actionLabel: string;
}

function statusOf(err: unknown): number | null {
  if (!err || typeof err !== 'object') return null;
  const code = (err as { statusCode?: unknown }).statusCode;
  return typeof code === 'number' && Number.isFinite(code) ? code : null;
}

function retryAfterOf(err: unknown): number | null {
  if (!err || typeof err !== 'object') return null;
  const sec = (err as { retryAfterSec?: unknown }).retryAfterSec;
  return typeof sec === 'number' && Number.isFinite(sec) && sec > 0 ? Math.min(3600, Math.ceil(sec)) : null;
}

export function describeTelemetryFetchError(err: unknown): TelemetryFetchErrorView {
  const status = statusOf(err);

  if (status === 401) {
    return {
      kind: 'session',
      headline: 'Sessão vencida',
      detail: 'O site não conseguiu confirmar o seu acesso. Entre de novo para voltar a ver as leituras. Isso não é um problema da estação.',
      banner: 'Sua sessão venceu. Entre de novo para ver as leituras.',
      action: 'relogin',
      actionLabel: 'Entrar de novo',
    };
  }
  if (status === 403) {
    return {
      kind: 'forbidden',
      headline: 'Sem permissão para ver as leituras',
      detail: 'Esta conta não tem acesso às leituras desta estação. Isso não é um problema da estação.',
      banner: 'Esta conta não tem permissão para ver as leituras desta estação.',
      action: 'retry',
      actionLabel: 'Tentar Novamente',
    };
  }
  if (status === 429) {
    const sec = retryAfterOf(err);
    return {
      kind: 'rate_limit',
      headline: 'Muitas consultas seguidas',
      detail: 'O limite de consultas foi atingido. O site tenta de novo sozinho; a estação continua online.',
      banner: sec
        ? `Muitas consultas em sequência. Tente de novo em ${sec} s.`
        : 'Muitas consultas em sequência. Tente de novo em instantes.',
      action: 'retry',
      actionLabel: 'Tentar Novamente',
    };
  }
  if (status !== null && status >= 500) {
    return {
      kind: 'server',
      headline: 'Nuvem indisponível agora',
      detail: 'O serviço que entrega as leituras não respondeu. O site tenta de novo sozinho; isso não depende da estação.',
      banner: 'O serviço de leituras não respondeu agora. Tente de novo em instantes.',
      action: 'retry',
      actionLabel: 'Tentar Novamente',
    };
  }
  // Sem código (rede fora), tempo esgotado (408) ou qualquer outro caso: a frase de sempre.
  return {
    kind: 'network',
    headline: 'Não deu para conferir as leituras',
    detail: 'O site não conseguiu falar com a nuvem agora. Confira a internet deste aparelho.',
    banner: 'Não foi possível buscar as leituras agora. Confira a internet e tente de novo.',
    action: 'retry',
    actionLabel: 'Tentar Novamente',
  };
}
