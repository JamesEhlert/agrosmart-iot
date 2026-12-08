/**
 * Testes da 5.67.1 (pedido do titular, 08/12): no Histórico de Leituras a pressão do ar ocupa o
 * lugar da luminosidade quando a leitura tem barômetro; o eixo da pressão do gráfico não repete
 * rótulos ("1012, 1012, 1011, 1011" virou "1012, 1011.5, 1011").
 */
import { readFileSync } from 'node:fs';
import { resolve } from 'node:path';
import { describe, expect, it } from 'vitest';
import { formatPressureCell } from '../features/telemetry/components/TelemetryReadingsTable';
import { formatPressureAxis } from '../features/telemetry/components/TelemetryChartCard';

const raiz = resolve(__dirname, '..');
const src = (p: string) => readFileSync(resolve(raiz, p), 'utf8').replace(/\r\n/g, '\n');

describe('WEB-5671 pressão no histórico de leituras', () => {
  it('WEB-5671-01 célula da pressão: 1 casa e "—" sem leitura válida', () => {
    expect(formatPressureCell(1010.9)).toBe('1010.9 hPa');
    expect(formatPressureCell(1011)).toBe('1011.0 hPa');
    expect(formatPressureCell(null)).toBe('—');
    expect(formatPressureCell(undefined)).toBe('—');
    expect(formatPressureCell(Number.NaN)).toBe('—');
  });

  it('WEB-5671-02 lista, cartões e tabela trocam luz por pressão só com barômetro', () => {
    const t = src('features/telemetry/components/TelemetryReadingsTable.tsx');
    expect(t.match(/stationHasBarometer\(item\) \?/g)?.length).toBe(3); // lista, cartões e dica da tabela
    expect(t).toContain("{pageHasPressure ? 'Pressão' : 'Luz'}");
    expect(t).toContain('const pageHasPressure = pageItems.some((it) => stationHasBarometer(it));');
    // a luz continua para leituras sem barômetro (firmware antigo)
    expect(t).toContain('Luz Solar');
    expect(t).toContain('label="Luz"');
  });
});

describe('WEB-5671 eixo da pressão no gráfico', () => {
  it('WEB-5671-03 rótulos distintos em passos de 0,5 hPa', () => {
    const ticks = [1010, 1010.5, 1011, 1011.5, 1012].map(formatPressureAxis);
    expect(ticks).toEqual(['1010', '1010.5', '1011', '1011.5', '1012']);
    expect(new Set(ticks).size).toBe(ticks.length);
    expect(formatPressureAxis(1010.2000000001)).toBe('1010.2');
    expect(formatPressureAxis(Number.NaN)).toBe('');
  });

  it('WEB-5671-04 o gráfico usa o formatador novo (sem Math.round no eixo)', () => {
    const c = src('features/telemetry/components/TelemetryChartCard.tsx');
    expect(c).toContain('formatter: formatPressureAxis,');
    expect(c).not.toContain('formatter: (v: number) => `${Math.round(v)}`');
  });
});
