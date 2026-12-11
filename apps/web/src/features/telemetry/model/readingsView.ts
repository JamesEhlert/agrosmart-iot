/**
 * =====================================================================================
 * ARQUIVO: src/features/telemetry/model/readingsView.ts
 * PROJETO: AgroSmart Precision System (AgroSmart Precision IoT V5 — Web)
 * AUTOR: James Rafael Ehlert Reinard
 * VERSÃO: v5.79.0 (tabela no computador, visão lembrada, firmware só quando muda); v5.58.0
 * PROPÓSITO: Regras puras da lista compacta de leituras (MOB-06): visão padrão por largura
 *            de tela e agrupamento por dia no fuso da estação.
 * =====================================================================================
 */

import { dayGroupLabel, stationParts } from './chartTime';

export type ReadingsViewMode = 'list' | 'cards' | 'table';

/**
 * Celular (até 639 px) abre na lista compacta; computador abre na TABELA (v5.79.0, UX-21: em
 * cartões, 1 hora de leituras ocupava ~8 mil pixels). Se a pessoa já escolheu uma visão neste
 * aparelho, ela vale (ver `readSavedReadingsView`).
 */
export function defaultReadingsView(win: { matchMedia?: (q: string) => { matches: boolean } } | undefined =
  typeof window !== 'undefined' ? window : undefined): ReadingsViewMode {
  try {
    return win?.matchMedia?.('(max-width: 639px)').matches ? 'list' : 'table';
  } catch {
    return 'table';
  }
}

/** v5.79.0: chave da visão escolhida (só neste navegador; não é dado pessoal). */
export const READINGS_VIEW_STORAGE_KEY = 'agrosmart.readings.view';

const VIEW_MODES: readonly ReadingsViewMode[] = ['list', 'cards', 'table'];

/** Visão guardada, se for uma das 3 conhecidas; senão `null` (valor estranho é ignorado). */
export function readSavedReadingsView(storage: Pick<Storage, 'getItem'> | undefined =
  typeof localStorage !== 'undefined' ? localStorage : undefined): ReadingsViewMode | null {
  try {
    const v = storage?.getItem(READINGS_VIEW_STORAGE_KEY);
    return v && (VIEW_MODES as readonly string[]).includes(v) ? (v as ReadingsViewMode) : null;
  } catch {
    return null;
  }
}

export function saveReadingsView(mode: ReadingsViewMode, storage: Pick<Storage, 'setItem'> | undefined =
  typeof localStorage !== 'undefined' ? localStorage : undefined): void {
  try { storage?.setItem(READINGS_VIEW_STORAGE_KEY, mode); } catch { /* modo privado: só não lembra */ }
}

/**
 * v5.79.0: a versão do firmware aparece só na 1ª linha da página e quando muda em relação à
 * linha de cima (leituras da mais nova para a mais antiga). Assim uma atualização salta aos olhos.
 */
export function showFirmwareAt(items: ReadonlyArray<{ fw?: string | null }>, idx: number): boolean {
  const fw = items[idx]?.fw;
  if (!fw) return false;
  return idx === 0 || items[idx - 1]?.fw !== fw;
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

