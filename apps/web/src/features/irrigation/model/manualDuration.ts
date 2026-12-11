/**
 * =====================================================================================
 * ARQUIVO: src/features/irrigation/model/manualDuration.ts
 * PROJETO: AgroSmart Precision IoT V5 — Web
 * VERSÃO: v5.73.0 (UX-06)
 * PROPÓSITO: Regras puras (sem React) da duração da rega manual em SEGUNDOS.
 *
 *   Pedido do titular (11/12/2026): regar 10, 11, 12 s… com precisão, e um tempo padrão só
 *   para o botão do site e o botão da caixa. A SendCommand já aceita `duration` em segundos
 *   (1..`MAX_DURATION_SECONDS` = 900) e o firmware também (> 0, teto `MAX_VALVE_DURATION_S` = 900);
 *   só o site e o Firestore estavam em minutos.
 *
 *   Escala: 10 a 60 s de 1 em 1 s; depois de 30 em 30 s até 15 min. Titular até 900 s,
 *   convidado até 300 s (mesmo teto do servidor, `DEMO_MAX_ON_DURATION_SEC`).
 *   O botão da caixa só aceita minutos inteiros (`btn_irrig_min`, 1..15) até o firmware 5.33.0.
 * =====================================================================================
 */

export const MANUAL_MIN_SECONDS = 10;
export const OWNER_MAX_SECONDS = 900;
export const DEMO_MAX_SECONDS = 300;
/** Padrão quando nada foi gravado (5 min, o mesmo de antes). */
export const DEFAULT_MANUAL_SECONDS = 300;

/** Todos os valores permitidos, em ordem: 10..60 (1 s) e 90..900 (30 s). */
export const MANUAL_DURATION_STEPS: readonly number[] = (() => {
  const steps: number[] = [];
  for (let s = MANUAL_MIN_SECONDS; s <= 60; s += 1) steps.push(s);
  for (let s = 90; s <= OWNER_MAX_SECONDS; s += 30) steps.push(s);
  return steps;
})();

export function maxManualSeconds(isDemoUser: boolean): number {
  return isDemoUser ? DEMO_MAX_SECONDS : OWNER_MAX_SECONDS;
}

/** Os passos que a pessoa pode escolher (o convidado para em 300 s). */
export function allowedSteps(isDemoUser: boolean): number[] {
  const max = maxManualSeconds(isDemoUser);
  return MANUAL_DURATION_STEPS.filter((s) => s <= max);
}

/** Leva qualquer número para o passo permitido mais próximo (empate: o menor). Inválido -> padrão. */
export function snapManualSeconds(value: number, isDemoUser: boolean): number {
  const steps = allowedSteps(isDemoUser);
  const v = Number.isFinite(value) ? value : DEFAULT_MANUAL_SECONDS;
  let best = steps[0];
  for (const s of steps) {
    if (Math.abs(s - v) < Math.abs(best - v)) best = s;
  }
  return best;
}

/** Posição do valor na escala (para o controle deslizante). */
export function stepIndexOf(seconds: number, isDemoUser: boolean): number {
  const steps = allowedSteps(isDemoUser);
  const snapped = snapManualSeconds(seconds, isDemoUser);
  return steps.indexOf(snapped);
}

/** Um passo para cima ou para baixo, sem sair da escala. */
export function stepBy(seconds: number, delta: -1 | 1, isDemoUser: boolean): number {
  const steps = allowedSteps(isDemoUser);
  const i = stepIndexOf(seconds, isDemoUser);
  return steps[Math.max(0, Math.min(steps.length - 1, i + delta))];
}

/** "45 s", "1 min", "1 min 30 s", "15 min". */
export function formatManualDuration(seconds: number): string {
  const s = Math.max(0, Math.round(seconds));
  if (s < 60) return `${s} s`;
  const m = Math.floor(s / 60);
  const r = s % 60;
  return r === 0 ? `${m} min` : `${m} min ${r} s`;
}

/**
 * Minutos inteiros para o que só entende minutos: o botão da caixa (`btn_irrig_min`, firmware
 * até 5.32.x) e o campo antigo `manual_valve_duration` (1..15). Arredonda e fica em 1..15.
 */
export function wholeMinutesFor(seconds: number): number {
  const m = Math.round((Number.isFinite(seconds) ? seconds : DEFAULT_MANUAL_SECONDS) / 60);
  return Math.max(1, Math.min(15, m));
}

/**
 * Tempo padrão guardado: o campo novo em segundos quando existe e é válido; senão o antigo em
 * minutos (estações gravadas antes da 5.73.0); senão 5 min.
 */
export function resolveDefaultManualSeconds(
  savedSeconds: number | null | undefined,
  savedMinutes: number | null | undefined,
): number {
  if (
    typeof savedSeconds === 'number' &&
    Number.isInteger(savedSeconds) &&
    savedSeconds >= MANUAL_MIN_SECONDS &&
    savedSeconds <= OWNER_MAX_SECONDS
  ) {
    return snapManualSeconds(savedSeconds, false);
  }
  if (typeof savedMinutes === 'number' && Number.isFinite(savedMinutes) && savedMinutes >= 1) {
    return snapManualSeconds(Math.min(15, Math.trunc(savedMinutes)) * 60, false);
  }
  return DEFAULT_MANUAL_SECONDS;
}

/** Duração efetiva de um LIGAR manual: escolha da vez (ou o padrão) dentro da escala e do teto. */
export function resolveManualValveSeconds(
  overrideSeconds: number | undefined,
  defaultSeconds: number,
  isDemoUser: boolean,
): number {
  return snapManualSeconds(overrideSeconds ?? defaultSeconds, isDemoUser);
}

/**
 * v5.74.0 (UX-11): atalhos da tela inicial (pedido do titular): 30 s, 1, 5, 10 e 15 min. Valem só
 * para aquela rega; o tempo padrão (ajuste fino) fica em Configurações. Se o padrão não for um dos
 * atalhos, ele entra na lista, em ordem. Para o convidado, os acima do teto aparecem desabilitados.
 */
export const MANUAL_SHORTCUT_SECONDS: readonly number[] = [30, 60, 300, 600, 900];

export interface ManualShortcut {
  seconds: number;
  label: string;
  isDefault: boolean;
  allowed: boolean;
}

export function manualShortcuts(defaultSeconds: number, isDemoUser: boolean): ManualShortcut[] {
  const def = snapManualSeconds(defaultSeconds, false);
  const all = MANUAL_SHORTCUT_SECONDS.includes(def)
    ? [...MANUAL_SHORTCUT_SECONDS]
    : [...MANUAL_SHORTCUT_SECONDS, def].sort((a, b) => a - b);
  const max = maxManualSeconds(isDemoUser);
  return all.map((s) => ({ seconds: s, label: formatManualDuration(s), isDefault: s === def, allowed: s <= max }));
}

/**
 * v5.74.1 (UX-12): âncora do card do tempo padrão em Configurações. O link "mudar em Configurações"
 * da tela inicial leva até ele, dá o destaque (`revealAnchor`) e põe o foco no controle do tempo.
 */
export const MANUAL_DEFAULT_ANCHOR_ID = 'tempo-padrao-rega';
export const MANUAL_DEFAULT_INPUT_ID = 'op-manual-duration';
