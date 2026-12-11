/**
 * Testes da 5.74.1 (UX-12): o link "mudar em Configurações" do card de irrigação leva direto ao
 * card do tempo padrão, que recebe o destaque e o foco (pedido do titular, 11/12/2026).
 */
import { readFileSync } from 'node:fs';
import { resolve } from 'node:path';
import { describe, expect, it } from 'vitest';
import { MANUAL_DEFAULT_ANCHOR_ID, MANUAL_DEFAULT_INPUT_ID } from '../features/irrigation/model/manualDuration';

const src = (p: string) => readFileSync(resolve(__dirname, '..', p), 'utf8').replace(/\r\n/g, '\n');

describe('WEB-5741 UX-12: atalho até o tempo padrão', () => {
  it('WEB-5741-01 o card do tempo padrão tem a âncora e o controle tem o id do foco', () => {
    expect(MANUAL_DEFAULT_ANCHOR_ID).toBe('tempo-padrao-rega');
    const op = src('features/station-settings/components/OperationalSettingsCard.tsx');
    expect(op).toContain('id={MANUAL_DEFAULT_ANCHOR_ID}');
    expect(op).toContain('id={MANUAL_DEFAULT_INPUT_ID}');
    expect(op).toContain('scroll-mt-40');
    expect(MANUAL_DEFAULT_INPUT_ID).toBe('op-manual-duration');
  });

  it('WEB-5741-02 o link rola até o card, destaca (revealAnchor) e foca o controle', () => {
    const card = src('features/irrigation/components/ValveControlCard.tsx');
    expect(card).toContain('revealAnchor([MANUAL_DEFAULT_ANCHOR_ID])');
    expect(card).toContain('document.getElementById(MANUAL_DEFAULT_INPUT_ID)?.focus({ preventScroll: true })');
    expect(card).toContain('data-testid="valve-default-link"');
  });

  it('WEB-5741-03 o destaque respeita "reduzir movimento" (sem piscar, só o contorno)', () => {
    const css = src('app/styles/globals.css');
    expect(css).toMatch(/@media \(prefers-reduced-motion: reduce\) \{\s*\.anchor-flash \{ animation: none;/);
    expect(src('shared/lib/revealAnchor.ts')).toContain("prefersReducedMotion() ? 'auto' : 'smooth'");
  });
});
