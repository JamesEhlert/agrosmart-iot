/**
 * =====================================================================================
 * ARQUIVO: src/features/telemetry/model/pressureTrend.ts
 * PROJETO: AgroSmart Precision System (AgroSmart Precision IoT V5 — Web)
 * AUTOR: James Rafael Ehlert Reinard
 * DATA DE ATUALIZAÇÃO: 2026-12-08T22:00:00Z (UTC)
 * VERSÃO: v5.67.0
 * PROPÓSITO: (SENS-01, FEAT-05) Regras puras e testáveis da tendência da pressão do ar e do
 *            risco de chuva que cruza a estação com a previsão da Open-Meteo.
 *
 *  Tendência = pressão de agora menos a mediana das leituras de ~3 h atrás. Três horas é a
 *  janela padrão dos boletins meteorológicos ("tendência barométrica"). A mediana de uns
 *  20 min de leituras ignora um pico isolado. As faixas seguem os termos usados em boletins
 *  marítimos: até 1,5 hPa "devagar", de 1,6 a 3,5 hPa normal e 3,6 hPa ou mais "rápido".
 *
 *  Cuidado honesto: a pressão também sobe e desce sozinha duas vezes por dia (a "maré
 *  atmosférica", cerca de 1 a 2 hPa nas nossas latitudes). Por isso só uma queda de 1,6 hPa
 *  ou mais conta, e o aviso forte exige também a previsão concordar.
 * =====================================================================================
 */

import type { TelemetryModel } from './telemetry.types';

export const TREND_HOURS = 3;
/** Metade da janela pedida à AWS ao redor de "há 3 h" (20 min, ~40 leituras a cada 30 s). */
export const TREND_WINDOW_HALF_MIN = 10;
/** Tolerância ao casar as leituras antigas com a hora da leitura atual. */
export const TREND_MATCH_TOLERANCE_MIN = 20;
/** Mínimo de leituras antigas para confiar na mediana. */
export const TREND_MIN_SAMPLES = 3;
/** Leitura atual mais velha que isso (estação offline): sem tendência. */
export const TREND_MAX_AGE_MIN = 15;

export const STEADY_HPA = 0.5;
export const MODERATE_HPA = 1.6;
export const FAST_HPA = 3.6;

/** Aviso forte: queda >= 1,6 hPa e previsão >= 50% nas próximas 6 h (ou queda rápida e >= 30%). */
export const RAIN_PROB_WITH_FALL = 50;
export const RAIN_PROB_WITH_FAST_FALL = 30;

const HOUR_MS = 3600 * 1000;
const MIN_MS = 60 * 1000;

export type PressureTrendKind =
  | 'unknown'
  | 'steady'
  | 'rising_slow'
  | 'rising'
  | 'rising_fast'
  | 'falling_slow'
  | 'falling'
  | 'falling_fast';

export interface PressureTrend {
  kind: PressureTrendKind;
  deltaHpa: number | null;
  label: string;
}

/** Janela pedida à AWS: 20 min centrados em "agora menos 3 h". */
export function trendWindow(nowMs: number): { startMs: number; endMs: number } {
  const center = nowMs - TREND_HOURS * HOUR_MS;
  return {
    startMs: center - TREND_WINDOW_HALF_MIN * MIN_MS,
    endMs: center + TREND_WINDOW_HALF_MIN * MIN_MS,
  };
}

export function median(values: number[]): number | null {
  const v = values.filter((x) => Number.isFinite(x)).sort((a, b) => a - b);
  if (v.length === 0) return null;
  const mid = Math.floor(v.length / 2);
  return v.length % 2 === 1 ? v[mid] : (v[mid - 1] + v[mid]) / 2;
}

/**
 * Variação da pressão em 3 h (hPa, 1 casa). `null` quando falta dado para afirmar algo:
 * sem pressão agora, leitura atual velha, ou menos de 3 leituras de ~3 h atrás.
 */
export function computePressureDelta3h(
  current: Pick<TelemetryModel, 'pressureHpa' | 'timestamp'> | null,
  past: Array<Pick<TelemetryModel, 'pressureHpa' | 'timestamp'>>,
  nowMs: number,
): number | null {
  const p = current?.pressureHpa;
  if (!current || p === null || p === undefined || !Number.isFinite(p)) return null;
  const curMs = current.timestamp.getTime();
  if (!Number.isFinite(curMs) || nowMs - curMs > TREND_MAX_AGE_MIN * MIN_MS) return null;
  const target = curMs - TREND_HOURS * HOUR_MS;
  const old = past
    .filter((t) => {
      const ts = t.timestamp.getTime();
      return (
        t.pressureHpa !== null &&
        t.pressureHpa !== undefined &&
        Number.isFinite(t.pressureHpa) &&
        Math.abs(ts - target) <= TREND_MATCH_TOLERANCE_MIN * MIN_MS
      );
    })
    .map((t) => t.pressureHpa as number);
  if (old.length < TREND_MIN_SAMPLES) return null;
  const ref = median(old);
  if (ref === null) return null;
  return Math.round((p - ref) * 10) / 10;
}

export function classifyPressureTrend(deltaHpa: number | null): PressureTrend {
  if (deltaHpa === null || !Number.isFinite(deltaHpa)) {
    return { kind: 'unknown', deltaHpa: null, label: 'Tendência em cálculo' };
  }
  const a = Math.abs(deltaHpa);
  if (a < STEADY_HPA) return { kind: 'steady', deltaHpa, label: 'Estável' };
  const up = deltaHpa > 0;
  if (a < MODERATE_HPA) {
    return { kind: up ? 'rising_slow' : 'falling_slow', deltaHpa, label: up ? 'Subindo devagar' : 'Caindo devagar' };
  }
  if (a < FAST_HPA) return { kind: up ? 'rising' : 'falling', deltaHpa, label: up ? 'Subindo' : 'Caindo' };
  return { kind: up ? 'rising_fast' : 'falling_fast', deltaHpa, label: up ? 'Subindo rápido' : 'Caindo rápido' };
}

/** "−2,1 hPa em 3 h" (vírgula decimal e sinal de menos tipográfico). */
export function formatPressureDelta(deltaHpa: number | null): string {
  if (deltaHpa === null || !Number.isFinite(deltaHpa)) return '';
  const sign = deltaHpa > 0 ? '+' : deltaHpa < 0 ? '−' : '±';
  return `${sign}${Math.abs(deltaHpa).toFixed(1).replace('.', ',')} hPa em ${TREND_HOURS} h`;
}

/** Texto curto do card: "Caindo · −2,1 hPa em 3 h". */
export function describePressureTrend(trend: PressureTrend): string {
  if (trend.kind === 'unknown') return 'Tendência em cálculo (precisa de 3 h de leituras)';
  return `${trend.label} · ${formatPressureDelta(trend.deltaHpa)}`;
}

export type RainRiskLevel = 'none' | 'watch' | 'high';

export interface RainRiskInput {
  deltaHpa: number | null;
  /** Maior chance de chuva (%) nas próximas 6 h da Open-Meteo; null sem previsão. */
  next6hProbPct: number | null;
}

export interface RainRisk {
  level: RainRiskLevel;
  deltaHpa: number | null;
  next6hProbPct: number | null;
}

/**
 * Cruza a estação com a previsão:
 *  - 'high': caiu >= 1,6 hPa e a previsão dá >= 50%, ou caiu >= 3,6 hPa e a previsão dá >= 30%;
 *  - 'watch': caiu >= 3,6 hPa mas a previsão não concorda (ou não há previsão);
 *  - 'none': o resto (pressão estável, subindo, ou queda pequena que a maré explica).
 */
export function assessRainRisk(input: RainRiskInput): RainRisk {
  const { deltaHpa, next6hProbPct } = input;
  const base = { deltaHpa, next6hProbPct };
  if (deltaHpa === null || !Number.isFinite(deltaHpa) || deltaHpa > -MODERATE_HPA) {
    return { level: 'none', ...base };
  }
  const prob = next6hProbPct !== null && Number.isFinite(next6hProbPct) ? next6hProbPct : null;
  const fast = deltaHpa <= -FAST_HPA;
  if (prob !== null && (prob >= RAIN_PROB_WITH_FALL || (fast && prob >= RAIN_PROB_WITH_FAST_FALL))) {
    return { level: 'high', ...base };
  }
  return { level: fast ? 'watch' : 'none', ...base };
}
