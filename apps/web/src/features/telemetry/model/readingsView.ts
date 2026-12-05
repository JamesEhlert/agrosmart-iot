/**
 * =====================================================================================
 * ARQUIVO: src/features/telemetry/model/readingsView.ts
 * PROJETO: AgroSmart Precision System (AgroSmart Precision IoT V5 — Web)
 * AUTOR: James Rafael Ehlert Reinard
 * VERSÃO: v5.58.0
 * PROPÓSITO: Regras puras da lista compacta de leituras (MOB-06): visão padrão por largura
 *            de tela e agrupamento por dia no fuso da estação.
 * =====================================================================================
 */

import { dayGroupLabel, stationParts } from './chartTime';

export type ReadingsViewMode = 'list' | 'cards' | 'table';

/** Celular (até 639 px) abre na lista compacta; computador continua nos cartões. */
export function defaultReadingsView(win: { matchMedia?: (q: string) => { matches: boolean } } | undefined =
  typeof window !== 'undefined' ? window : undefined): ReadingsViewMode {
  try {
    return win?.matchMedia?.('(max-width: 639px)').matches ? 'list' : 'cards';
  } catch {
    return 'cards';
  }
}

/** Agrupa as leituras da página por dia (no fuso da estação), mantendo a ordem e a numeração. */
export function groupReadingsByDay<T extends { timestamp: Date }>(
  items: readonly T[],
  firstNumber: number,
  tzOffset: number,
  nowMs: number,
): Array<{ key: string; label: string; rows: Array<{ item: T; n: number }> }> {
  const groups: Array<{ key: string; label: string; rows: Array<{ item: T; n: number }> }> = [];
  items.forEach((item, idx) => {
    const ms = item.timestamp.getTime();
    const key = stationParts(ms, tzOffset).dayKey;
    let g = groups[groups.length - 1];
    if (!g || g.key !== key) {
      g = { key, label: dayGroupLabel(ms, nowMs, tzOffset), rows: [] };
      groups.push(g);
    }
    g.rows.push({ item, n: firstNumber + idx });
  });
  return groups;
}

