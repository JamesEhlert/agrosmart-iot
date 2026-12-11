/**
 * =====================================================================================
 * ARQUIVO: src/features/schedules/model/clockDial.ts
 * PROJETO: AgroSmart Precision System (AgroSmart Precision IoT V5 — Web)
 * AUTOR: James Rafael Ehlert Reinard
 * DATA DE ATUALIZAÇÃO: 2026-12-11T08:40:00Z (UTC)
 * VERSÃO: v5.78.0 (UX-18)
 * PROPÓSITO: Geometria pura do relógio analógico do horário da agenda (estilo do seletor de
 *            horário do Android, 24 h): anel de fora 12, 1…11; anel de dentro 00, 13…23;
 *            minutos 00…59 com rótulos de 5 em 5. Converte toque/arraste (ângulo e distância
 *            do centro) em hora ou minuto, e hora/minuto em posição. Sem React, para testar.
 * =====================================================================================
 */

/** Raio de cada anel, em fração do raio do mostrador (centro = 0, borda = 1). */
export const OUTER_RING = 0.8;
export const INNER_RING = 0.52;
/** Toque mais perto do centro que isto cai no anel de dentro (00, 13…23). */
export const RING_SPLIT = (OUTER_RING + INNER_RING) / 2;

/** Ordem dos rótulos no mostrador, começando no topo e girando no sentido do relógio. */
export const OUTER_HOURS: readonly number[] = [12, 1, 2, 3, 4, 5, 6, 7, 8, 9, 10, 11];
export const INNER_HOURS: readonly number[] = [0, 13, 14, 15, 16, 17, 18, 19, 20, 21, 22, 23];
export const MINUTE_LABELS: readonly number[] = [0, 5, 10, 15, 20, 25, 30, 35, 40, 45, 50, 55];

/**
 * Deslocamento do ponto em relação ao centro → ângulo em graus (0 = topo, sentido do relógio,
 * 0 ≤ a < 360) e distância relativa ao raio (0 = centro, 1 = borda).
 */
export function polarFromOffset(dx: number, dy: number, radius: number): { angle: number; ratio: number } {
  const deg = (Math.atan2(dx, -dy) * 180) / Math.PI;
  const angle = ((deg % 360) + 360) % 360;
  const ratio = radius > 0 ? Math.hypot(dx, dy) / radius : 0;
  return { angle, ratio };
}

/** Ângulo + distância → hora 0..23 (anel de dentro: 00 e 13…23). */
export function hourFromPolar(angle: number, ratio: number): number {
  const slot = Math.round((((angle % 360) + 360) % 360) / 30) % 12;
  return ratio < RING_SPLIT ? INNER_HOURS[slot] : OUTER_HOURS[slot];
}

/** Ângulo → minuto 0..59 (de 1 em 1, para o arraste fino). */
export function minuteFromAngle(angle: number): number {
  return Math.round((((angle % 360) + 360) % 360) / 6) % 60;
}

/** Onde fica a hora no mostrador. */
export function hourPosition(hour: number): { angle: number; ring: number } {
  const h = ((Math.trunc(hour) % 24) + 24) % 24;
  const inner = h === 0 || h > 12;
  return { angle: (h % 12) * 30, ring: inner ? INNER_RING : OUTER_RING };
}

/** Onde fica o minuto no mostrador (sempre no anel de fora). */
export function minutePosition(minute: number): { angle: number; ring: number } {
  const m = ((Math.trunc(minute) % 60) + 60) % 60;
  return { angle: m * 6, ring: OUTER_RING };
}

/** Posição em % do quadrado do mostrador (para `left`/`top` em CSS). */
export function toPercent(angle: number, ring: number): { left: number; top: number } {
  const rad = (angle * Math.PI) / 180;
  const r = ring * 50;
  return { left: 50 + r * Math.sin(rad), top: 50 - r * Math.cos(rad) };
}

/** Um passo no mostrador com volta (23 → 00, 59 → 00). */
export function wrapStep(value: number, delta: number, mode: 'hour' | 'minute'): number {
  const size = mode === 'hour' ? 24 : 60;
  return (((value + delta) % size) + size) % size;
}
