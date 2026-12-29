/**
 * =====================================================================================
 * ARQUIVO: src/features/telemetry/model/stationStorage.ts
 * PROJETO: AgroSmart Precision System (AgroSmart Precision IoT V5 — Web)
 * AUTOR: James Rafael Ehlert Reinard
 * DATA DE ATUALIZAÇÃO: 2026-12-07T21:30:00Z (UTC)
 * VERSÃO: v5.69.0 (WEB-SD-01: erro de gravação antigo com o cartão funcionando = "recuperou sozinho")
 * VERSÃO ANTERIOR: v5.62.0 (SD-3a, WEB-51)
 * PROPÓSITO: Regras puras (testadas) do bloco "Cartão de memória" e da linha de
 *            "Autodiagnóstico" do card Saúde da estação. Só leitura da telemetria; os
 *            limites espelham o firmware 5.30.x (180 dias de histórico, limpeza abaixo de
 *            20% livre).
 * =====================================================================================
 */

import { formatPendingBytes } from '../../../shared/lib/formatters';
import type { StationRecovery, StationStorage } from './telemetry.types';

export type HealthTone = 'ok' | 'warn' | 'alert';

/** Iguais ao firmware 5.30.x (HIST_RETENTION_DAYS / HIST_MIN_FREE_PCT). */
export const HIST_RETENTION_DAYS = 180;
export const HIST_MIN_FREE_PCT = 20;
/** Uso a partir do qual a estação começa a apagar o histórico mais antigo. */
export const STORAGE_WARN_USED_PCT = 100 - HIST_MIN_FREE_PCT;
/**
 * v5.69.0 (WEB-SD-01): com o cartão funcionando, um erro de gravação mais velho que isto deixa de
 * ser aviso. O contador é "desde o boot" e no campo ninguém reinicia a placa: sem esta regra, um
 * único erro (cartão tirado e recolocado, por exemplo) deixava o card âmbar para sempre.
 */
export const SD_ERROR_RECOVERED_AFTER_S = 3600;

/** "há 40 s", "há 12 min", "há 3 h 5 min", "há 2 d 4 h". */
export function formatAgo(seconds: number): string {
  const s = Math.max(0, Math.floor(seconds));
  if (s < 60) return `há ${s} s`;
  const min = Math.floor(s / 60);
  if (min < 60) return `há ${min} min`;
  const h = Math.floor(min / 60);
  if (h < 24) return min % 60 > 0 ? `há ${h} h ${min % 60} min` : `há ${h} h`;
  const d = Math.floor(h / 24);
  return h % 24 > 0 ? `há ${d} d ${h % 24} h` : `há ${d} d`;
}

/** O último erro de gravação é antigo e o cartão está funcionando? (sem o campo: não se sabe) */
export function writeErrorsRecovered(s: StationStorage, sdOk: boolean): boolean {
  const ago = s.writeErrorAgoS;
  return sdOk && s.writeErrors > 0 && typeof ago === 'number' && ago >= SD_ERROR_RECOVERED_AFTER_S;
}

export interface StorageSummary {
  tone: HealthTone;
  /** 0–100 para a barra; null quando a estação ainda não mediu. */
  usedPct: number | null;
  headline: string;
  items: string[];
}

function plural(n: number, um: string, varios: string): string {
  return n === 1 ? um : varios;
}

/** Texto e tom do bloco "Cartão de memória". */
export function describeStorage(s: StationStorage, sdOk: boolean): StorageSummary {
  const items: string[] = [];

  if (s.usedPct !== null) {
    const livre = s.freeMb !== null ? ` • ${s.freeMb} MB livres` : '';
    items.push(`Uso: ${s.usedPct}%${livre}`);
  } else if (s.freeMb !== null) {
    items.push(`${s.freeMb} MB livres`);
  }

  if (s.histDays !== null) {
    const apagados =
      s.histDeleted > 0
        ? ` • ${s.histDeleted} ${plural(s.histDeleted, 'dia antigo apagado', 'dias antigos apagados')} desde o boot`
        : '';
    items.push(`Histórico: ${s.histDays} ${plural(s.histDays, 'dia guardado', 'dias guardados')} (máx. ${HIST_RETENTION_DAYS})${apagados}`);
  } else if (s.histDeleted > 0) {
    items.push(`Histórico: ${s.histDeleted} ${plural(s.histDeleted, 'dia antigo apagado', 'dias antigos apagados')} desde o boot`);
  }

  const fila = formatPendingBytes(s.pendingBytes);
  const aguardando =
    s.unconfirmedLines !== null && s.unconfirmedLines > 0
      ? ` • ${s.unconfirmedLines} ${plural(s.unconfirmedLines, 'leitura aguardando', 'leituras aguardando')} confirmação`
      : '';
  items.push(`Fila de envio: ${fila}${aguardando}`);

  if (s.verifyFails > 0 || s.repairs > 0) {
    const n = Math.max(s.verifyFails, s.repairs);
    items.push(`Conferência das gravações: ${n} ${plural(n, 'falha corrigida', 'falhas corrigidas')} automaticamente desde o boot`);
  }
  const recovered = writeErrorsRecovered(s, sdOk);
  if (s.writeErrors > 0) {
    const ultimo = typeof s.writeErrorAgoS === 'number' ? `; o último ${formatAgo(s.writeErrorAgoS)}` : '';
    items.push(`${s.writeErrors} ${plural(s.writeErrors, 'erro', 'erros')} de gravação desde o boot${ultimo}`);
  }
  if (s.queueFull > 0) {
    items.push(`Fila cheia: ${s.queueFull} ${plural(s.queueFull, 'leitura mantida', 'leituras mantidas')} na memória até abrir espaço`);
  }
  if (s.lost > 0) {
    items.push(`${s.lost} ${plural(s.lost, 'trecho perdido', 'trechos perdidos')} sem cópia na memória desde o boot`);
  }

  let tone: HealthTone = 'ok';
  let headline = 'Cartão de memória OK';
  if (!sdOk) {
    tone = 'alert';
    headline = 'Cartão de memória indisponível';
  } else if (s.lost > 0) {
    tone = 'alert';
    headline = 'Cartão de memória com perda de dados';
  } else if (s.queueFull > 0) {
    tone = 'warn';
    headline = 'Fila do cartão cheia';
  } else if (s.usedPct !== null && s.usedPct >= STORAGE_WARN_USED_PCT) {
    tone = 'warn';
    headline = 'Cartão de memória quase cheio (limpeza automática ativa)';
  } else if (recovered) {
    headline = 'Cartão de memória OK (recuperou sozinho)';
  } else if (s.writeErrors > 0) {
    tone = 'warn';
    headline = 'Cartão de memória com erros de gravação';
  }
  return { tone, usedPct: s.usedPct, headline, items };
}

/** v5.90.0 (WEB-CRASH-SLOW-01): os mesmos números do firmware (`CRASH_SLOW_ALERT_LEVEL`, `CRASH_SLOW_MAX_LEVEL`). */
export const CRASH_SLOW_ALERT_LEVEL = 5;
export const CRASH_SLOW_MAX_LEVEL = 8;

/**
 * v5.90.0 (WEB-CRASH-SLOW-01): texto do alerta de travamentos repetidos. Antes o site mostrava só
 * "alerta geral no autodiagnóstico", sem dizer o que era nem o que fazer. O nível não é uma contagem
 * exata (ele também desce com o tempo), por isso o texto fala em nível e não em "N vezes".
 */
export function describeCrashSlow(level: number): string {
  const shown = Math.min(Math.max(Math.trunc(level), 0), CRASH_SLOW_MAX_LEVEL);
  return (
    `A estação reiniciou sozinha por travamento várias vezes nos últimos dias (nível ${shown} de ${CRASH_SLOW_MAX_LEVEL}). ` +
    'Ela continua regando; confira a fonte de energia e veja se há firmware novo. O aviso some depois de cerca de 2 dias sem travar.'
  );
}

/** Linha "Autodiagnóstico": só aparece quando há algo a contar. */
export function describeRecovery(r: StationRecovery): { tone: HealthTone; items: string[] } | null {
  const items: string[] = [];
  if (r.i2cRecoveries > 0) {
    items.push(`Barramento I²C: ${r.i2cRecoveries} ${plural(r.i2cRecoveries, 'recuperação automática', 'recuperações automáticas')} desde o boot`);
  } else if (r.i2cErrors > 0) {
    items.push(`Barramento I²C: ${r.i2cErrors} ${plural(r.i2cErrors, 'falha de leitura', 'falhas de leitura')} desde o boot`);
  }
  if (r.crashStreak > 0 && !r.safeMode) {
    items.push(
      r.crashStreak === 1
        ? '1 reinício anormal recente (modo seguro a partir de 3 seguidos)'
        : `${r.crashStreak} reinícios anormais seguidos (modo seguro a partir de 3)`,
    );
  }
  // v5.90.0 (WEB-CRASH-SLOW-01): abaixo do nível de alerta o número já aparece aqui, como histórico.
  if (r.crashSlow > 0) {
    items.push(
      r.crashSlow >= CRASH_SLOW_ALERT_LEVEL
        ? `Travamentos repetidos: nível ${Math.min(r.crashSlow, CRASH_SLOW_MAX_LEVEL)} de ${CRASH_SLOW_MAX_LEVEL} (em alerta; cai 1 a cada 12 h sem travar)`
        : `Travamentos recentes: nível ${r.crashSlow} de ${CRASH_SLOW_MAX_LEVEL} (alerta a partir de ${CRASH_SLOW_ALERT_LEVEL}; cai 1 a cada 12 h sem travar)`,
    );
  }
  if (r.telemetryTrimmed > 0) {
    items.push(`${r.telemetryTrimmed} ${plural(r.telemetryTrimmed, 'campo de diagnóstico omitido', 'campos de diagnóstico omitidos')} para a leitura caber no cartão`);
  }
  if (items.length === 0) return null;
  const tone: HealthTone =
    r.crashStreak > 0 || r.i2cRecoveries > 0 || r.crashSlow >= CRASH_SLOW_ALERT_LEVEL ? 'warn' : 'ok';
  return { tone, items };
}
