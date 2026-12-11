/**
 * Testes da 5.80.1 (UX-30): tudo que abre tem um jeito claro de fechar, também no FIM do que
 * abriu (no celular o botão de cima sai da tela). Pedido do titular, 11/12/2026.
 */
import { readdirSync, readFileSync } from 'node:fs';
import { resolve } from 'node:path';
import { describe, expect, it } from 'vitest';

const src = (p: string) => readFileSync(resolve(__dirname, '..', p), 'utf8').replace(/\r\n/g, '\n');

describe('WEB-5801 UX-30: abrir e fechar', () => {
  it('WEB-5801-01 HideFooter devolve a rolagem e o foco ao botão que abriu', () => {
    const h = src('shared/ui/HideFooter.tsx');
    expect(h).toContain('onHide();');
    expect(h).toContain("block: 'nearest'");
    expect(h).toContain('el.focus({ preventScroll: true })');
    expect(h).toContain("prefersReducedMotion() ? 'auto' : 'smooth'");
    expect(src('shared/ui/index.ts')).toContain("export { HideFooter } from './HideFooter';");
  });

  it('WEB-5801-02 "Agora na estação" e "Saúde da estação" fecham também pelo fim', () => {
    const now = src('features/monitor/components/StationNowCard.tsx');
    expect(now).toContain('{expanded && <HideFooter onHide={() => setExpanded(false)} returnTo={toggleRef}');
    expect(now).toContain('ref={toggleRef}');
    const health = src('features/telemetry/components/StationHealthCard.tsx');
    expect(health).toContain('{expanded && <HideFooter onHide={() => setExpanded(false)} returnTo={toggleRef} testId="health-hide" />}');
  });

  it('WEB-5801-03 explicação das leituras: o link diz "Ocultar explicação" e há botão no fim', () => {
    const r = src('features/telemetry/components/TelemetryReadingsTable.tsx');
    expect(r).toContain("{showLegend ? 'Ocultar explicação' : 'O que significa cada medida?'}");
    expect(r).toContain('aria-controls="readings-legend"');
    expect(r).toContain('<HideFooter label="Ocultar explicação" onHide={() => setShowLegend(false)} returnTo={legendBtnRef}');
  });

  it('WEB-5801-04 painéis de datas (Leituras e Logs) têm "Cancelar"', () => {
    expect(src('features/telemetry/components/TelemetryReadingsTable.tsx')).toContain('data-testid="readings-custom-cancel"');
    expect(src('features/events/components/EventsTimeline.tsx')).toContain('data-testid="log-custom-cancel"');
  });

  it('WEB-5801-05 etapas do firmware: botão com texto de abrir/ocultar, seta e fim', () => {
    const o = src('features/firmware-update/components/OtaExecutivePanel.tsx');
    expect(o).toContain("{stepsOpen ? 'Ocultar as 4 etapas' : 'Como a atualização funciona (4 etapas)'}");
    expect(o).toContain('aria-expanded={stepsOpen}');
    expect(o).toContain('<HideFooter label="Ocultar as 4 etapas"');
    expect(o).not.toContain('<details');
  });

  it('WEB-5801-06 "Detalhes técnicos" (<details>) dizem "Ocultar" quando abertos', () => {
    for (const f of ['features/events/components/EventAuditModal.tsx', 'app/App.tsx']) {
      const s = src(f);
      expect(s, f).toContain('<span className="hidden group-open:inline">Ocultar detalhes técnicos</span>');
      expect(s, f).toMatch(/<details className="group /);
    }
  });

  it('WEB-5801-07 nenhum <details> no site sem o texto de ocultar (guarda para telas novas)', () => {
    const root = resolve(__dirname, '..');
    const all = (readdirSync(root, { recursive: true }) as string[]).filter((f) => f.endsWith('.tsx') && !f.includes('test'));
    const culpados: string[] = [];
    for (const f of all) {
      const s = readFileSync(resolve(root, f), 'utf8');
      const n = (s.match(/<details/g) ?? []).length;
      if (n && (s.match(/group-open:inline">Ocultar/g) ?? []).length < n) culpados.push(f);
    }
    expect(culpados).toEqual([]);
  });
});
