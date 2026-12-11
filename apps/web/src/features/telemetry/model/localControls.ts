/**
 * =====================================================================================
 * ARQUIVO: src/features/telemetry/model/localControls.ts
 * PROJETO: AgroSmart Precision System (AgroSmart Precision IoT V5 — Web)
 * AUTOR: James Rafael Ehlert Reinard
 * DATA DE ATUALIZAÇÃO: 2026-12-08T00:00:00Z (UTC)
 * VERSÃO: v5.65.0 (proteção do botão do display, firmware 5.30.4: describeDisplayButtonProtection)
 * VERSÃO ANTERIOR: v5.41.0
 * PROPÓSITO: Textos do display e dos botões da estação (firmware 5.27.0), usados no cartão
 *            de Configurações e na Saúde da estação.
 * =====================================================================================
 */

import { StationLocalControls } from './telemetry.types';

/** "4 min 05 s" / "1 h 02 min" para o tempo até a tela apagar. */
export function formatDisplayLeft(seconds: number): string {
  const s = Math.max(0, Math.round(seconds));
  if (s < 60) return `${s} s`;
  const h = Math.floor(s / 3600);
  const m = Math.floor((s % 3600) / 60);
  const r = s % 60;
  if (h > 0) return `${h} h ${String(m).padStart(2, '0')} min`;
  return `${m} min ${String(r).padStart(2, '0')} s`;
}

/**
 * Texto do estado atual da tela. `ageS` = idade da leitura (o prazo é descontado), para não
 * prometer "apaga em 5 min" com base numa leitura de minutos atrás.
 */
export function describeDisplayState(lc: StationLocalControls, ageS: number = 0): string {
  if (!lc.displayOn) return 'Apagada';
  if (lc.displayLeftS <= 0) return 'Ligada';
  const left = lc.displayLeftS - Math.max(0, ageS);
  if (left <= 0) return lc.displayDefaultOn ? 'Ligada' : 'Apagando (prazo encerrado)';
  if (left < 60) return 'Ligada · apaga em menos de 1 min';
  return `Ligada · apaga em ~${formatDisplayLeft(Math.max(1, Math.round(left / 60)) * 60).replace(/ 00 s$/, '').replace(/ 00 min$/, '')}`;
}

/**
 * v5.72.0 (UX-02): a tela está acesa agora? Decide o botão único "Acender / Apagar".
 * Com prazo informado e já vencido pela idade da leitura, conta como apagada (a não ser no padrão
 * "sempre ligada", em que ela volta a ficar acesa).
 */
export function isDisplayEffectivelyOn(lc: StationLocalControls, ageS: number = 0): boolean {
  if (!lc.displayOn) return false;
  if (lc.displayLeftS <= 0) return true;
  return lc.displayLeftS - Math.max(0, ageS) > 0 || lc.displayDefaultOn;
}

/** Idade (s) de uma leitura; 0 se a data for inválida ou do futuro. */
export function readingAgeS(readingAt: Date | null | undefined, nowMs: number = Date.now()): number {
  const t = readingAt?.getTime();
  if (typeof t !== 'number' || Number.isNaN(t) || t <= 0) return 0;
  return Math.max(0, Math.round((nowMs - t) / 1000));
}

/**
 * v5.65.0 (FW-BTN-2): proteção do botão do display desde o último reinício (firmware 5.30.4+).
 * null quando nada foi ignorado. A pausa é proteção, não defeito: tom informativo.
 */
export function describeDisplayButtonProtection(lc: StationLocalControls): string | null {
  const ign = Math.max(0, lc.displayTapIgnored || 0);
  const pauses = Math.max(0, lc.displayPauses || 0);
  if (ign === 0 && pauses === 0) return null;
  const parts: string[] = [];
  if (pauses > 0) parts.push(`${pauses} ${pauses === 1 ? 'pausa' : 'pausas'} anti-abuso`);
  if (ign > 0) parts.push(`${ign} ${ign === 1 ? 'aperto ignorado' : 'apertos ignorados'}`);
  return `botão do display: ${parts.join(', ')} desde o último reinício`;
}

/** Linha curta para a Saúde da estação. */
export function describeLocalControlsSummary(
  lc: StationLocalControls,
  ageS: number = 0,
): { tone: 'ok' | 'warn'; text: string } {
  const parts = [`Display: ${describeDisplayState(lc, ageS).toLowerCase()}`];
  parts.push(lc.displayDefaultOn ? 'padrão sempre ligada' : 'padrão apagada (acende pelo botão)');
  if (lc.btnIrrigMin) parts.push(`botão de irrigação: ${lc.btnIrrigMin} min`);
  const prot = describeDisplayButtonProtection(lc);
  if (prot) parts.push(prot);
  if (lc.btnFault > 0) {
    const which = lc.btnFault === 3 ? 'os dois botões travados' : lc.btnFault & 2 ? 'botão de irrigação travado' : 'botão do display travado';
    return { tone: 'warn', text: `${parts.join(' · ')} · ${which} (ignorado pela estação)` };
  }
  return { tone: 'ok', text: parts.join(' · ') };
}
