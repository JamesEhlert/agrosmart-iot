/**
 * =====================================================================================
 * ARQUIVO: src/features/telemetry/model/chartAgg.ts
 * PROJETO: AgroSmart Precision System (AgroSmart Precision IoT V5 — Web)
 * VERSÃO: v5.86.1 (DATA-QUAL-01: extremo impossível de resumo antigo não vira mínima/máxima); v5.86.0 (DATA-01)
 * PROPÓSITO: Regras puras dos gráficos com pontos RESUMIDOS (GetTelemetry 5.31.0+, `agg=auto`).
 *            A estação grava uma leitura a cada 30 s; um gráfico de 24 h lia ~2.900 leituras e o de
 *            7 dias vinha cortado. Agora o servidor devolve um ponto por intervalo (15 min, 1 h, 1 dia…)
 *            com a média no lugar do valor e, em `agg`, quantas leituras o ponto resume e a mínima e a
 *            máxima de verdade. Aqui ficam: os períodos do seletor, o nome do intervalo, o fuso em
 *            minutos para o servidor alinhar os intervalos, e o resumo (mín/média/máx) que usa os
 *            extremos reais em vez da mínima e da máxima das médias.
 *            Sem React e sem ECharts: tudo testável.
 * =====================================================================================
 */

import { isAggExtremePlausible } from './sensorPlausibility';
import type { TelemetryModel } from './telemetry.types';

const HOUR_MS = 3_600_000;
const DAY_MS = 24 * HOUR_MS;

/**
 * Pontos pedidos ao servidor nos gráficos (o servidor aceita até 400). Com 400: 24 h = 15 min por
 * ponto, 7 dias = 30 min, 30 dias = 2 h e 1 ano = 1 dia (com 240 o ano caía em pontos de 2 dias).
 */
export const CHART_AGG_POINTS = 400;
/** Maior período aceito pelo servidor com `agg=auto` (GetTelemetry 5.31.0: 400 dias). */
export const MAX_CHART_WINDOW_DAYS = 400;

export type ChartPresetKey = '6h' | '24h' | '7d' | '30d' | '1a' | 'custom';

export interface ChartPreset {
  key: ChartPresetKey;
  label: string;
  /** Rótulo curto do celular. */
  short: string;
  /** Tamanho do período; null = datas escolhidas no calendário. */
  windowMs: number | null;
}

export const CHART_PRESETS: readonly ChartPreset[] = [
  { key: '6h', label: 'Últimas 6h', short: '6 h', windowMs: 6 * HOUR_MS },
  { key: '24h', label: 'Últimas 24h', short: '24 h', windowMs: DAY_MS },
  { key: '7d', label: '7 Dias', short: '7 d', windowMs: 7 * DAY_MS },
  { key: '30d', label: '30 Dias', short: '30 d', windowMs: 30 * DAY_MS },
  { key: '1a', label: '1 Ano', short: '1 ano', windowMs: 365 * DAY_MS },
  { key: 'custom', label: 'Calendário', short: 'Datas', windowMs: null },
];

export function presetWindowMs(key: ChartPresetKey): number | null {
  return CHART_PRESETS.find((p) => p.key === key)?.windowMs ?? null;
}

/** Período do calendário maior que o servidor aceita? */
export function exceedsMaxWindow(start: Date, end: Date): boolean {
  return end.getTime() - start.getTime() > MAX_CHART_WINDOW_DAYS * DAY_MS;
}

/**
 * Fuso da estação em minutos, para o servidor alinhar os intervalos ao relógio local (o ponto de
 * "1 dia" vai de meia-noite a meia-noite da estação). O servidor só aceita múltiplos de 15 min entre
 * UTC-12 e UTC+14; fora disso devolve null e o parâmetro não é enviado (intervalos em UTC).
 */
export function timezoneMinutes(offsetHours: number): number | null {
  if (!Number.isFinite(offsetHours)) return null;
  const minutes = Math.round(offsetHours * 60);
  if (minutes < -720 || minutes > 840 || minutes % 15 !== 0) return null;
  return minutes;
}

/** "15 min", "1 h", "6 h", "1 dia", "7 dias" — tamanho do intervalo que cada ponto resume. */
export function bucketLabel(bucketS: number): string {
  if (!Number.isFinite(bucketS) || bucketS <= 0) return '';
  if (bucketS % 86_400 === 0) {
    const d = bucketS / 86_400;
    return d === 1 ? '1 dia' : `${d} dias`;
  }
  if (bucketS % 3_600 === 0) return `${bucketS / 3_600} h`;
  if (bucketS % 60 === 0) return `${bucketS / 60} min`;
  return `${bucketS} s`;
}

/** Série do gráfico → campo do bloco `sensors`/`agg` da API. */
export const AGG_FIELD_BY_SERIES: Readonly<Record<string, string>> = {
  soil: 'soil_moisture',
  air_hum: 'air_humidity',
  temp: 'air_temp',
  pressure: 'pressure_hpa',
  light: 'light_level',
  rain: 'rain_pct',
  uv: 'uv_index',
};

export interface AggRange {
  /** v5.86.1: null quando o extremo gravado é fisicamente impossível (resumo anterior à TelemetryRollup 5.1.0). */
  min: number | null;
  max: number | null;
  /** Leituras que o ponto resume. */
  n: number;
}

/**
 * Mínima e máxima reais do intervalo para a série; null quando o ponto é uma leitura comum.
 * v5.86.1 (DATA-QUAL-01): resumo gravado antes da TelemetryRollup 5.1.0 pode trazer um extremo impossível
 * (149,8 °C, −29,6 °C, 0 %); esse extremo vira null e o ponto entra na mínima/máxima só pela média
 * (o peso `n` continua o mesmo).
 */
export function aggRange(item: Pick<TelemetryModel, 'agg'>, seriesKey: string): AggRange | null {
  const agg = item.agg;
  const field = AGG_FIELD_BY_SERIES[seriesKey];
  if (!agg || !field) return null;
  const min = agg.min[field];
  const max = agg.max[field];
  if (!Number.isFinite(min) || !Number.isFinite(max)) return null;
  return {
    min: isAggExtremePlausible(field, min) ? min : null,
    max: isAggExtremePlausible(field, max) ? max : null,
    n: agg.n,
  };
}

export interface SeriesStats {
  last: number | null;
  min: number | null;
  avg: number | null;
  max: number | null;
  validCount: number;
}

/**
 * Última, mínima, média e máxima de uma série. Em pontos resumidos a mínima e a máxima são as reais
 * do intervalo (um pico de 30 s não some na média de 15 min) e a média pesa cada ponto pelo número de
 * leituras que ele resume.
 */
export function seriesStats(
  items: readonly TelemetryModel[],
  isValid: (item: TelemetryModel) => boolean,
  valueOf: (item: TelemetryModel) => number,
  seriesKey: string,
): SeriesStats {
  let count = 0;
  let weight = 0;
  let sum = 0;
  let min = Number.POSITIVE_INFINITY;
  let max = Number.NEGATIVE_INFINITY;
  let last: number | null = null;
  for (const item of items) {
    if (!isValid(item)) continue;
    const v = valueOf(item);
    if (!Number.isFinite(v)) continue;
    const range = aggRange(item, seriesKey);
    const w = range ? Math.max(1, range.n) : 1;
    count += 1;
    weight += w;
    sum += v * w;
    const lo = range && range.min !== null ? Math.min(range.min, v) : v;
    const hi = range && range.max !== null ? Math.max(range.max, v) : v;
    if (lo < min) min = lo;
    if (hi > max) max = hi;
    last = v;
  }
  if (count === 0) return { last: null, min: null, avg: null, max: null, validCount: 0 };
  return { last, min, avg: sum / weight, max, validCount: count };
}
