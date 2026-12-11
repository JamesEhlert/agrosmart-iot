/**
 * =====================================================================================
 * ARQUIVO: src/features/schedules/model/timePicker.ts
 * PROJETO: AgroSmart Precision System (AgroSmart Precision IoT V5 — Web)
 * AUTOR: James Rafael Ehlert Reinard
 * DATA DE ATUALIZAÇÃO: 2026-12-11T07:50:00Z (UTC)
 * VERSÃO: v5.77.0
 * PROPÓSITO: (UX-17) Regras puras do seletor de horário da agenda (24 h, "HH:MM"):
 *            passo de 1 h e de 5 min com volta (23 → 00), digitação direta com limites
 *            e atalhos de horários comuns. Sem React, para testar sem tela.
 * =====================================================================================
 */

export const TIME_RE = /^([01][0-9]|2[0-3]):[0-5][0-9]$/;
export const MINUTE_STEP = 5;
/** Horários comuns de rega (manhã cedo, meio-dia e fim de tarde). */
export const TIME_SHORTCUTS: ReadonlyArray<string> = ['06:00', '07:00', '08:00', '12:00', '17:00', '18:00'];

const pad = (n: number) => String(n).padStart(2, '0');

export function splitTime(time: string): { h: number; m: number } {
  if (!TIME_RE.test(time)) return { h: 8, m: 0 };
  const [h, m] = time.split(':').map(Number);
  return { h, m };
}

export function joinTime(h: number, m: number): string {
  const hh = ((Math.trunc(h) % 24) + 24) % 24;
  const mm = Math.min(59, Math.max(0, Math.trunc(m)));
  return `${pad(hh)}:${pad(mm)}`;
}

/**
 * Um passo para cima (+1) ou para baixo (−1). Hora anda de 1 em 1 com volta (23 → 00).
 * Minuto anda de 5 em 5 e "encaixa" no múltiplo de 5 (07:26 + → 07:30; 07:26 − → 07:25);
 * passar de 55 ou de 00 só muda o minuto (volta a 00 ou a 55), não mexe na hora.
 */
export function stepTime(time: string, field: 'h' | 'm', direction: 1 | -1): string {
  const { h, m } = splitTime(time);
  if (field === 'h') return joinTime(h + direction, m);
  let next: number;
  if (direction === 1) next = Math.floor(m / MINUTE_STEP) * MINUTE_STEP + MINUTE_STEP;
  else next = m % MINUTE_STEP === 0 ? m - MINUTE_STEP : Math.floor(m / MINUTE_STEP) * MINUTE_STEP;
  if (next >= 60) next = 0;
  if (next < 0) next = 60 - MINUTE_STEP;
  return joinTime(h, next);
}

/** Só dígitos, no máximo 2 (o que a pessoa está digitando no campo). */
export function cleanDigits(raw: string): string {
  return raw.replace(/\D/g, '').slice(0, 2);
}

/**
 * Valor digitado → número válido do campo, ou null se vazio/inválido (aí o campo volta ao
 * valor anterior). Hora 0–23; minuto 0–59. Nunca "corrige" 75 para 59 sem avisar: devolve null.
 */
export function parseField(raw: string, field: 'h' | 'm'): number | null {
  const digits = cleanDigits(raw);
  if (!digits) return null;
  const n = Number(digits);
  const max = field === 'h' ? 23 : 59;
  return Number.isInteger(n) && n >= 0 && n <= max ? n : null;
}
