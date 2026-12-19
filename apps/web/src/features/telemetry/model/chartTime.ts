/**
 * =====================================================================================
 * ARQUIVO: src/features/telemetry/model/chartTime.ts
 * PROJETO: AgroSmart Precision System (AgroSmart Precision IoT V5 — Web)
 * AUTOR: James Rafael Ehlert Reinard
 * VERSÃO: v5.58.0
 * PROPÓSITO: Regras puras do eixo de tempo real dos gráficos (WEB-27) e da lista compacta
 *            de leituras (MOB-06). Sem React, sem ECharts: tudo testável.
 *            - Antes, o eixo era de categorias: 10 min sem dados e 7 h sem dados ocupavam
 *              o mesmo espaço (rótulos 04:10 → 09:12 → 16:42 igualmente espaçados).
 *            - Agora cada ponto fica no seu instante, e um intervalo sem leituras vira um
 *              buraco na linha (ponto nulo), contado e explicado na barra de cobertura.
 * =====================================================================================
 */

const MIN_MS = 60_000;
const HOUR_MS = 3_600_000;
const DAY_MS = 86_400_000;

/** Nunca chamar de "lacuna" algo menor que isto (envio normal pode variar). */
export const GAP_MIN_MS = 10 * MIN_MS;
/** Lacuna = mais que N vezes o intervalo típico entre leituras (e no mínimo GAP_MIN_MS). */
export const GAP_FACTOR = 3;

/** Mediana do intervalo entre leituras consecutivas (robusta a rajadas de leitura por evento). */
export function medianStepMs(timestamps: readonly number[]): number | null {
  const diffs: number[] = [];
  for (let i = 1; i < timestamps.length; i += 1) {
    const d = timestamps[i] - timestamps[i - 1];
    if (Number.isFinite(d) && d > 0) diffs.push(d);
  }
  if (diffs.length === 0) return null;
  diffs.sort((a, b) => a - b);
  return diffs[Math.floor(diffs.length / 2)];
}

export function gapThresholdMs(timestamps: readonly number[]): number {
  const step = medianStepMs(timestamps);
  return Math.max(GAP_MIN_MS, step ? step * GAP_FACTOR : 0);
}

export interface TimeGap {
  startMs: number;
  endMs: number;
}

/** Intervalos sem leitura maiores que o limiar (timestamps em ordem crescente). */
export function findGaps(timestamps: readonly number[], thresholdMs = gapThresholdMs(timestamps)): TimeGap[] {
  const gaps: TimeGap[] = [];
  for (let i = 1; i < timestamps.length; i += 1) {
    if (timestamps[i] - timestamps[i - 1] > thresholdMs) gaps.push({ startMs: timestamps[i - 1], endMs: timestamps[i] });
  }
  return gaps;
}

/**
 * Pontos `[instante, valor]` para um eixo `type: 'time'`, com um ponto nulo no meio de cada
 * lacuna (com `connectNulls: false` a linha se interrompe ali). Valor inválido também vira nulo.
 */
export function buildTimeSeriesData<T>(
  items: readonly T[],
  timeOf: (item: T) => number,
  valueOf: (item: T) => number | null,
  thresholdMs: number,
): Array<[number, number | null]> {
  const out: Array<[number, number | null]> = [];
  let prev: number | null = null;
  for (const item of items) {
    const t = timeOf(item);
    if (!Number.isFinite(t)) continue;
    if (prev !== null && t - prev > thresholdMs) out.push([Math.round((prev + t) / 2), null]);
    out.push([t, valueOf(item)]);
    prev = t;
  }
  return out;
}

const pad = (n: number) => String(n).padStart(2, '0');

/** Partes de data/hora no fuso da estação (não no fuso do navegador de quem vê). */
export function stationParts(
  ms: number,
  tzOffsetHours: number,
): { dd: string; mo: string; yyyy: string; hh: string; mi: string; dayKey: string } {
  const off = Number.isFinite(tzOffsetHours) ? tzOffsetHours : -3;
  const d = new Date(ms + off * HOUR_MS);
  const dd = pad(d.getUTCDate());
  const mo = pad(d.getUTCMonth() + 1);
  const yyyy = String(d.getUTCFullYear());
  return { dd, mo, yyyy, hh: pad(d.getUTCHours()), mi: pad(d.getUTCMinutes()), dayKey: `${yyyy}-${mo}-${dd}` };
}

/** Acima disto o período atravessa meses: a hora deixa de ajudar e o ano passa a fazer falta (v5.86.0). */
export const LONG_SPAN_MS = 60 * DAY_MS;

/**
 * Rótulo do eixo: só a hora em janelas de até 36 h; data + hora em janelas maiores; e só a data, com
 * o ano, em janelas de meses (v5.86.0: no gráfico de 1 ano "17/12 00:00" não dizia de que ano).
 */
export function formatAxisTime(ms: number, tzOffsetHours: number, spanMs: number): string {
  const p = stationParts(ms, tzOffsetHours);
  if (spanMs <= 36 * HOUR_MS) return p.hh === '00' && p.mi === '00' ? `${p.dd}/${p.mo}` : `${p.hh}:${p.mi}`;
  if (spanMs > LONG_SPAN_MS) return `${p.dd}/${p.mo}/${p.yyyy.slice(-2)}`;
  return `${p.dd}/${p.mo}\n${p.hh}:${p.mi}`;
}

/** Data de começo/fim do período na frase "De … até …": com o ano e sem a hora em janelas de meses. */
export function formatSpanMoment(ms: number, tzOffsetHours: number, spanMs: number): string {
  const p = stationParts(ms, tzOffsetHours);
  if (spanMs > LONG_SPAN_MS) return `${p.dd}/${p.mo}/${p.yyyy}`;
  return `${p.dd}/${p.mo} ${p.hh}:${p.mi}`;
}

/** "3 h 20 min", "45 min", "2 d 4 h" — duração de uma lacuna, para a barra de cobertura. */
export function formatGapDuration(ms: number): string {
  if (ms >= DAY_MS) {
    const d = Math.floor(ms / DAY_MS);
    const h = Math.floor((ms % DAY_MS) / HOUR_MS);
    return h ? `${d} d ${h} h` : `${d} d`;
  }
  if (ms >= HOUR_MS) {
    const h = Math.floor(ms / HOUR_MS);
    const m = Math.floor((ms % HOUR_MS) / MIN_MS);
    return m ? `${h} h ${m} min` : `${h} h`;
  }
  return `${Math.max(1, Math.round(ms / MIN_MS))} min`;
}

/** Título do grupo de leituras do dia (lista compacta): "Hoje", "Ontem" ou "dd/mm". */
export function dayGroupLabel(ms: number, nowMs: number, tzOffsetHours: number): string {
  const day = stationParts(ms, tzOffsetHours).dayKey;
  if (day === stationParts(nowMs, tzOffsetHours).dayKey) return 'Hoje';
  if (day === stationParts(nowMs - DAY_MS, tzOffsetHours).dayKey) return 'Ontem';
  const p = stationParts(ms, tzOffsetHours);
  return `${p.dd}/${p.mo}`;
}
