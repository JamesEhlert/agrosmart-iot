/**
 * =====================================================================================
 * ARQUIVO: src/features/telemetry/model/telemetryEvidence.ts
 * PROJETO: AgroSmart Precision IoT V5 — Web
 * VERSÃO: v5.82.1 (WEB-STALE-FOCUS-01, achado do titular em 16/12/2026)
 * PROPÓSITO: Até que instante o site TEM PROVA da idade da última leitura.
 *
 * O defeito: com a aba em segundo plano (outro site, outro aplicativo, celular bloqueado), o
 * TanStack Query PARA a consulta de 30 s (`refetchIntervalInBackground` = false) e o navegador
 * congela ou atrasa os temporizadores. A cópia da leitura fica parada no tempo, mas a tela media a
 * idade dela com o relógio de AGORA. Ao voltar (ou em qualquer redesenho no meio, como a presença
 * chegando pelo Firestore), a conta dava "leitura de 10 min atrás" → topo vermelho "Sem leituras
 * recentes" até a próxima consulta trazer a leitura nova, alguns segundos depois. A estação nunca
 * parou: quem parou de perguntar foi o site.
 *
 * A regra: a idade da leitura só pode crescer enquanto o site continua perguntando à nuvem. Se a
 * última resposta da API (`dataUpdatedAt` do TanStack) é mais velha que uma rodada da consulta, a
 * idade é medida no instante em que ainda havia prova (`dataUpdatedAt + rodada + folga`), ou seja,
 * a tela continua mostrando o último estado CONFERIDO até a conferência nova chegar (ao voltar para
 * a aba ela é feita na hora: `refetchOnWindowFocus` no `useLatestTelemetry`).
 *
 * Por que não esconde uma queda de verdade: com a estação parada e o site perguntando, cada
 * resposta (mesmo com a leitura velha de sempre) renova o `dataUpdatedAt`, e a idade cresce
 * normalmente até "Sem leituras recentes". Se é o SITE que não consegue perguntar (internet do
 * celular caiu, API fora), o topo diz isso (`telemetryCheckFailed` em `stationNow.ts`) em vez de
 * culpar a estação.
 * =====================================================================================
 */

/** Rodada da consulta da leitura mais recente no Monitor (`useLatestTelemetry`, padrão). */
export const LATEST_TELEMETRY_POLL_MS = 30_000;

/** Folga para a resposta da API chegar depois do início da rodada. */
export const TELEMETRY_CHECK_GRACE_MS = 5_000;

function validMs(v: number | null | undefined): v is number {
  return typeof v === 'number' && Number.isFinite(v) && v > 0;
}

/**
 * A cópia local da leitura passou do prazo de uma rodada sem ser conferida?
 * Sem nenhuma resposta ainda (`dataUpdatedAt` 0) não há o que conferir: false.
 */
export function isTelemetryCheckOverdue(
  nowMs: number,
  dataUpdatedAt: number | null | undefined,
  pollMs: number = LATEST_TELEMETRY_POLL_MS,
): boolean {
  if (!validMs(dataUpdatedAt) || !Number.isFinite(nowMs)) return false;
  const poll = validMs(pollMs) ? pollMs : LATEST_TELEMETRY_POLL_MS;
  return nowMs - dataUpdatedAt > poll + TELEMETRY_CHECK_GRACE_MS;
}

/**
 * Instante usado para medir a idade da leitura: o relógio de agora enquanto o site está
 * conferindo em dia; senão, o último instante coberto pela última resposta da API.
 * Nunca fica no futuro do relógio e nunca anda para trás de `dataUpdatedAt`.
 */
export function telemetryEvidenceNowMs(
  nowMs: number,
  dataUpdatedAt: number | null | undefined,
  pollMs: number = LATEST_TELEMETRY_POLL_MS,
): number {
  if (!validMs(dataUpdatedAt) || !Number.isFinite(nowMs)) return nowMs;
  const poll = validMs(pollMs) ? pollMs : LATEST_TELEMETRY_POLL_MS;
  return Math.min(nowMs, dataUpdatedAt + poll + TELEMETRY_CHECK_GRACE_MS);
}
