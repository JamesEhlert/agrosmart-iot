/**
 * Testes da 5.58.0: telas de dados.
 * - WEB-27: eixo de tempo real nos gráficos, com lacunas visíveis (antes, eixo de categorias:
 *   10 min e 7 h sem dados ocupavam o mesmo espaço).
 * - MOB-07: legenda = chips dos sensores (roláveis no celular); gráfico de 300 px no celular.
 * - MOB-06: Leituras em lista compacta, agrupada por dia, padrão no celular.
 */
import { readFileSync } from 'node:fs';
import { resolve } from 'node:path';
import { describe, expect, it } from 'vitest';
import {
  buildTimeSeriesData,
  dayGroupLabel,
  findGaps,
  formatAxisTime,
  formatGapDuration,
  gapThresholdMs,
  GAP_MIN_MS,
  medianStepMs,
  stationParts,
} from '../features/telemetry/model/chartTime';
import { defaultReadingsView, groupReadingsByDay } from '../features/telemetry/model/readingsView';

const src = (p: string) => readFileSync(resolve(__dirname, '..', p), 'utf8');
const semComentarios = (s: string) => s.replace(/\/\*[\s\S]*?\*\//g, '').replace(/^\s*\/\/.*$/gm, '');
const MIN = 60_000;
const H = 3_600_000;
// 2026-12-05T12:00:00Z (09:00 em UTC−3)
const T0 = Date.UTC(2026, 11, 5, 12, 0, 0);

describe('WEB-27 eixo de tempo real', () => {
  it('WEB-558-01 intervalo típico pela mediana (rajadas por evento não enganam) e limiar mínimo de 10 min', () => {
    const cada30s = Array.from({ length: 20 }, (_, i) => T0 + i * 30_000);
    expect(medianStepMs(cada30s)).toBe(30_000);
    expect(gapThresholdMs(cada30s)).toBe(GAP_MIN_MS);
    const cada20min = Array.from({ length: 10 }, (_, i) => T0 + i * 20 * MIN);
    expect(gapThresholdMs(cada20min)).toBe(60 * MIN);
    expect(medianStepMs([T0])).toBeNull();
  });

  it('WEB-558-02 estação desligada 7 h no meio do dia vira 1 lacuna', () => {
    const ts = [...Array.from({ length: 10 }, (_, i) => T0 + i * MIN), ...Array.from({ length: 10 }, (_, i) => T0 + 7 * H + i * MIN)];
    const gaps = findGaps(ts);
    expect(gaps).toHaveLength(1);
    expect(gaps[0].endMs - gaps[0].startMs).toBe(7 * H - 9 * MIN);
    expect(findGaps(ts.slice(0, 10))).toEqual([]);
  });

  it('WEB-558-03 série [instante, valor]: nulo no meio da lacuna e em leitura inválida', () => {
    const items = [{ t: T0, v: 1 }, { t: T0 + MIN, v: -1 }, { t: T0 + 2 * MIN, v: 3 }, { t: T0 + 2 * H, v: 4 }];
    const data = buildTimeSeriesData(items, (i) => i.t, (i) => (i.v < 0 ? null : i.v), 10 * MIN);
    expect(data).toEqual([[T0, 1], [T0 + MIN, null], [T0 + 2 * MIN, 3], [Math.round((T0 + 2 * MIN + T0 + 2 * H) / 2), null], [T0 + 2 * H, 4]]);
  });

  it('WEB-558-04 rótulos no fuso da ESTAÇÃO (não do navegador): hora em até 36 h, data+hora acima', () => {
    expect(formatAxisTime(T0, -3, 24 * H)).toBe('09:00');
    expect(formatAxisTime(T0, -5, 24 * H)).toBe('07:00');
    expect(formatAxisTime(Date.UTC(2026, 11, 5, 3, 0), -3, 24 * H)).toBe('05/12'); // meia-noite local
    expect(formatAxisTime(T0, -3, 7 * 24 * H)).toBe('05/12\n09:00');
  });

  it('WEB-558-05 duração da lacuna em linguagem simples', () => {
    expect(formatGapDuration(45 * MIN)).toBe('45 min');
    expect(formatGapDuration(3 * H + 20 * MIN)).toBe('3 h 20 min');
    expect(formatGapDuration(2 * H)).toBe('2 h');
    expect(formatGapDuration(2 * 24 * H + 4 * H)).toBe('2 d 4 h');
  });

  it('WEB-558-06 o gráfico usa o eixo de tempo, sem legenda do ECharts, com horário da estação e lacunas', () => {
    const card = semComentarios(src('features/telemetry/components/TelemetryChartCard.tsx'));
    expect(card).toContain("type: 'time' as const");
    expect(card).not.toContain("type: 'category'");
    expect(card).not.toMatch(/LegendComponent|legend:/);
    expect(card).toContain('buildTimeSeriesData(');
    expect(card).toContain('connectNulls: false');
    expect(card).toContain('formatter: (val: number) => formatAxisTime(val, tzOffset, spanMs)');
    // web 5.86.0 (DATA-01): mesmo horário da estação; em períodos de meses mostra o ano e dispensa a hora
    expect(card).toContain('labelFormatter: (val: number) => formatSpanMoment(val, tzOffset, spanMs)');
    expect(card).toContain('data-testid="chart-gaps"');
  });
});

describe('MOB-07 gráfico no celular', () => {
  it('WEB-558-07 chips dos sensores são a legenda (cor visível mesmo desligado) e quebram a linha no celular (v5.75.0, WEB-58)', () => {
    const card = src('features/telemetry/components/TelemetryChartCard.tsx');
    expect(card).toContain('aria-label="Sensores no gráfico (legenda)"');
    // v5.77.0 (UX-14): chips menores (nome curto) e o escolhido "aceso" na cor do sensor
    expect(card).toContain('flex flex-wrap items-center gap-1.5 sm:gap-2" role="group" aria-label="Sensores no gráfico (legenda)"');
    expect(card).not.toContain('flex-nowrap sm:flex-wrap');
    expect(card).toContain('style={{ backgroundColor: sensor.color }}');
  });
  it('WEB-558-08 resumos em quadrinhos (v5.77.0, antes carrossel) e gráfico com 300 px (420 no computador)', () => {
    const card = src('features/telemetry/components/TelemetryChartCard.tsx');
    expect(card).toContain('data-testid="chart-stats"');
    expect(card).toContain('h-[300px] sm:h-[420px]');
  });
});

describe('MOB-06 leituras em lista compacta', () => {
  it('WEB-558-09 celular abre na lista; computador nos cartões; sem matchMedia não quebra', () => {
    expect(defaultReadingsView({ matchMedia: () => ({ matches: true }) })).toBe('list');
    expect(defaultReadingsView({ matchMedia: () => ({ matches: false }) })).toBe('table');
    expect(defaultReadingsView(undefined)).toBe('table');
    expect(defaultReadingsView({ matchMedia: () => { throw new Error('x'); } })).toBe('table');
  });

  it('WEB-558-10 agrupa por dia no fuso da estação, mantendo ordem e numeração', () => {
    const now = Date.UTC(2026, 11, 5, 15, 0); // 12:00 de 05/12 em UTC−3
    const items = [
      { timestamp: new Date(Date.UTC(2026, 11, 5, 14, 0)) }, // hoje 11:00
      { timestamp: new Date(Date.UTC(2026, 11, 5, 2, 30)) }, // 23:30 de 04/12 (ontem, no fuso)
      { timestamp: new Date(Date.UTC(2026, 11, 3, 12, 0)) }, // 03/12
    ];
    const g = groupReadingsByDay(items, 51, -3, now);
    expect(g.map((x) => x.label)).toEqual(['Hoje', 'Ontem', '03/12']);
    expect(g.flatMap((x) => x.rows.map((r) => r.n))).toEqual([51, 52, 53]);
    expect(dayGroupLabel(items[1].timestamp.getTime(), now, -3)).toBe('Ontem');
    expect(stationParts(items[1].timestamp.getTime(), -3)).toMatchObject({ hh: '23', mi: '30', dd: '04' });
  });

  it('WEB-558-11 a lista tem botão próprio, rótulos acessíveis e nenhuma cor hexadecimal nova', () => {
    const t = src('features/telemetry/components/TelemetryReadingsTable.tsx');
    expect(t).toContain("aria-pressed={viewMode === 'list'}");
    expect(t).toContain('data-testid="readings-compact"');
    expect(t).toContain('<span className="sr-only">{label}</span>');
    const bloco = t.slice(t.indexOf('data-testid="readings-compact"'), t.indexOf("viewMode === 'cards' ? ("));
    expect(bloco).not.toMatch(/\[#[0-9A-Fa-f]{6}\]/);
  });

  it('WEB-558-12 versão 5.58.0 ou posterior da série 5.5x', () => {
    expect(JSON.parse(readFileSync(resolve(__dirname, '../../package.json'), 'utf8')).version).toMatch(/^5\.(5[8-9]|[6-9]\d)\.\d+$/);
  });
});
