/**
 * Testes da 5.56.0: celular mais leve — Leituras na barra e Logs no "Mais", folha "Mais"
 * enxuta, cartão "Agora" compacto, cabeçalho do Monitor curto e clima mais baixo no PC.
 */
import { readFileSync } from 'node:fs';
import { resolve } from 'node:path';
import { describe, expect, it } from 'vitest';
import { isMoreRoute, MOBILE_MORE_ROUTES, MOBILE_PRIMARY_ROUTES } from '../app/router/routeMeta';

const src = (p: string) => readFileSync(resolve(__dirname, '..', p), 'utf8');

describe('WEB-556 navegação do celular', () => {
  it('WEB-556-01 barra: Monitor, Gráficos, Leituras, Agenda (+ Mais); Logs vai para o Mais', () => {
    expect([...MOBILE_PRIMARY_ROUTES]).toEqual(['/monitor', '/charts', '/readings', '/schedules']);
    expect([...MOBILE_MORE_ROUTES]).toEqual(['/logs', '/settings', '/about']);
    expect(isMoreRoute('/logs')).toBe(true);
    expect(isMoreRoute('/readings')).toBe(false);
  });

  it('WEB-556-02 folha "Mais": lista enxuta com Logs, Configurações e Sobre; ferramentas numa linha', () => {
    const more = src('app/layouts/MobileMoreSheet.tsx');
    // v5.83.0 (UX-34): mesmo nome do título da página ("Logs & auditoria")
    expect(more).toContain("{ to: '/logs', label: 'Logs & auditoria'");
    expect(more).not.toContain("to: '/readings'");
    expect(more).toContain('className="mt-4 grid grid-cols-3 gap-2" aria-label="Ferramentas" role="group"');
    expect(more).toContain('data-testid="more-logout"');
  });
});

describe('WEB-556 cartão "Agora" e cabeçalho compactos', () => {
  it('WEB-556-03 (v5.72.0: celular e computador) os 4 valores numa linha; quadros só ao tocar em "Ver detalhes"', () => {
    const card = src('features/monitor/components/StationNowCard.tsx');
    expect(card).toContain('className="grid grid-cols-4 gap-1.5 lg:w-[30rem] lg:shrink-0"');
    expect(card).toContain('aria-expanded={expanded} aria-controls="station-now-details"');
    expect(card).toContain("${expanded ? 'grid' : 'hidden'}");
    expect(card).toContain("{view.level !== 'ok' && <p");
    expect(card).toContain("chip: telemetry?.soilFault ? 'Falha' : undefined");
  });

  it('WEB-556-04 cabeçalho do Monitor curto no celular, sem perder o nome acessível do botão', () => {
    const page = src('pages/MonitorPage.tsx');
    expect(page).toContain('<span>Online</span>'); // v5.72.0: sem a frase do mTLS em nenhuma tela
    expect(page).not.toContain('mTLS');
    expect(page).not.toContain('AgroTelemetryData_V5');
    expect(page).not.toContain('(error as Error)?.message');
    expect(page).toContain('className="hidden sm:inline-flex items-center gap-1.5 h-10 px-3 rounded-xl bg-surface border border-line text-xs font-bold text-ink"');
    expect(page).toContain('aria-label="Atualizar as leituras"');
    expect(page).toContain('<span className="hidden sm:inline">Atualizar</span>');
  });

  it('WEB-556-05 clima mais baixo no computador (no celular não muda)', () => {
    const w = src('features/weather/components/WeatherSummaryBanner.tsx');
    expect(w).toContain('text-white p-4 sm:p-5 lg:py-3 shadow-md');
    expect(w).toContain('text-4xl sm:text-5xl lg:text-4xl');
  });

  it('WEB-556-06 alça das janelas no celular visível (bg-line não existe como fundo)', () => {
    const d = src('shared/ui/Dialog.tsx');
    expect(d).toContain('h-1.5 w-10 rounded-full bg-slate-300');
    expect(d).not.toContain('rounded-full bg-line');
  });

  it('WEB-556-07 versão 5.56.x ou posterior da série 5.5x', () => {
    expect(JSON.parse(readFileSync(resolve(__dirname, '../../package.json'), 'utf8')).version).toMatch(/^5\.(5[6-9]|[6-9]\d)\.\d+$/);
  });
});
