/**
 * =====================================================================================
 * ARQUIVO: src/features/telemetry/model/quickChart.ts
 * PROJETO: AgroSmart Precision IoT V5 — Web
 * VERSÃO: v5.86.0 (DATA-01: 24 h lidas dos resumos de 15 min); v5.73.0 (UX-08)
 * PROPÓSITO: Regras puras do "gráfico rápido" que abre ao tocar num card de sensor:
 *            sempre as últimas 24 h, sem escolha de período (para isso há a página de gráficos).
 *
 *   Custo: UMA consulta ao GET /telemetry (24 h, reduzida no servidor a ~144 pontos, um a cada
 *   10 min) serve aos 6 cards: a chave de cache é por estação, não por sensor, e vale 5 min.
 *   Abrir e fechar o gráfico várias vezes não repete a consulta. Nada é buscado sem o clique.
 * =====================================================================================
 */

export const QUICK_CHART_WINDOW_MS = 24 * 60 * 60 * 1000;
/** Pontos pedidos ao servidor (downsample): 1 a cada 10 min em 24 h. */
export const QUICK_CHART_POINTS = 144;
/** Teto de itens lidos na janela (o mesmo da página de gráficos). */
export const QUICK_CHART_SERVER_LIMIT = 3000;
/** Dentro deste tempo o gráfico reaproveita a consulta anterior. */
export const QUICK_CHART_STALE_MS = 5 * 60 * 1000;

export function quickChartQueryKey(deviceId: string | null) {
  return ['telemetry', 'last-24h', deviceId] as const;
}

export function quickChartWindow(nowMs: number): { start: Date; end: Date } {
  return { start: new Date(nowMs - QUICK_CHART_WINDOW_MS), end: new Date(nowMs) };
}

export interface QuickChartStats {
  count: number;
  min: number | null;
  max: number | null;
  avg: number | null;
}

/**
 * Mínimo, média e máximo só das leituras válidas (falha de sensor não entra na conta).
 * v5.86.0 (DATA-01): `rangeOf` devolve a mínima, a máxima e a quantidade de leituras de um ponto
 * resumido; com ele os extremos são os reais do intervalo e a média pesa cada ponto pelo que resume.
 */
export function quickChartStats<T>(
  items: readonly T[],
  isValid: (item: T) => boolean,
  valueOf: (item: T) => number,
  rangeOf?: (item: T) => { min: number | null; max: number | null; n: number } | null,
): QuickChartStats {
  let count = 0;
  let weight = 0;
  let sum = 0;
  let min = Number.POSITIVE_INFINITY;
  let max = Number.NEGATIVE_INFINITY;
  for (const item of items) {
    if (!isValid(item)) continue;
    const v = valueOf(item);
    if (!Number.isFinite(v)) continue;
    const range = rangeOf ? rangeOf(item) : null;
    const w = range ? Math.max(1, range.n) : 1;
    count += 1;
    weight += w;
    sum += v * w;
    // v5.86.1 (DATA-QUAL-01): extremo impossível de um resumo antigo chega null; vale a média do ponto.
    const lo = range && range.min !== null ? Math.min(range.min, v) : v;
    const hi = range && range.max !== null ? Math.max(range.max, v) : v;
    if (lo < min) min = lo;
    if (hi > max) max = hi;
  }
  if (count === 0) return { count: 0, min: null, max: null, avg: null };
  return { count, min, max, avg: sum / weight };
}

/** "22,4 °C", "68 %", "1004 hPa", "3,2" (UV). */
export function formatQuickValue(value: number | null, unit: string): string {
  if (value === null || !Number.isFinite(value)) return '--';
  const digits = unit === '°C' || unit === '' ? 1 : 0;
  const text = value.toLocaleString('pt-BR', { minimumFractionDigits: digits, maximumFractionDigits: digits });
  return unit ? `${text} ${unit}` : text;
}
