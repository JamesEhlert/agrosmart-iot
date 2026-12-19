/**
 * Testes da 5.86.0 (DATA-01): gráficos leves em períodos longos. O servidor (GetTelemetry 5.31.0+) devolve
 * pontos RESUMIDOS (média, mínima e máxima por intervalo) lidos dos resumos de 15 min; aqui se confere o
 * que o site pede, como lê a resposta e como mostra, inclusive com uma Lambda antiga (sem `agg`).
 */
import { readFileSync } from 'node:fs';
import { resolve } from 'node:path';
import { beforeEach, describe, expect, it, vi } from 'vitest';

const fetchMock = vi.fn();
vi.mock('../shared/api/httpClient', () => ({ awsAuthenticatedFetch: (...args: unknown[]) => fetchMock(...args) }));

import { fetchTelemetryHistory } from '../features/telemetry/api/telemetryApi';
import { coverageSentence, SENSOR_SERIES } from '../features/telemetry/components/TelemetryChartCard';
import {
  AGG_FIELD_BY_SERIES,
  CHART_AGG_POINTS,
  CHART_PRESETS,
  MAX_CHART_WINDOW_DAYS,
  aggRange,
  bucketLabel,
  exceedsMaxWindow,
  presetWindowMs,
  seriesStats,
  timezoneMinutes,
} from '../features/telemetry/model/chartAgg';
import { formatAxisTime, formatSpanMoment } from '../features/telemetry/model/chartTime';
import { quickChartStats } from '../features/telemetry/model/quickChart';
import { parseTelemetryAgg, parseTelemetryAggMeta, parseTelemetryHistoryResponse, parseTelemetryItem } from '../features/telemetry/model/telemetry.schema';

const src = (p: string) => readFileSync(resolve(__dirname, '..', p), 'utf8').replace(/\r\n/g, '\n');
const semComentarios = (s: string) => s.replace(/\/\*[\s\S]*?\*\//g, '').replace(/\{\/\*[\s\S]*?\*\/\}/g, '').replace(/^\s*\/\/.*$/gm, '');

/** Ponto resumido como a GetTelemetry 5.31.0 devolve (timestamp = início do intervalo). */
const ponto = (ts: number, soil: number, min: number, max: number, n = 30) => ({
  device_id: 'estacao-exemplo-01',
  timestamp: ts,
  sensors: { soil_moisture: soil, air_temp: 22.4, air_humidity: 56, pressure_hpa: 1007.2, light_level: 30, rain_pct: 0, uv_index: 1.5 },
  sys: { aht_ok: true },
  agg: { n, min: { soil_moisture: min, air_temp: 21.9 }, max: { soil_moisture: max, air_temp: 23.1 } },
});
const soilConf = SENSOR_SERIES.find((s) => s.key === 'soil')!;
const tempConf = SENSOR_SERIES.find((s) => s.key === 'temp')!;

describe('DATA-01 o que o site pede ao servidor', () => {
  beforeEach(() => {
    fetchMock.mockReset();
    fetchMock.mockResolvedValue({ data: [], count: 0 });
  });

  const urlPedida = () => new URL(String(fetchMock.mock.calls[0][0]));

  it('WEB-586-01 com `agg` o pedido leva agg=auto e o fuso da estação em minutos', async () => {
    await fetchTelemetryHistory({
      deviceId: 'estacao-exemplo-01', startDate: new Date('2026-12-16T20:00:00Z'), endDate: new Date('2026-12-17T20:00:00Z'),
      limit: 3000, downsample: 240, agg: true, tzMinutes: -180,
    });
    const q = urlPedida().searchParams;
    expect(q.get('agg')).toBe('auto');
    expect(q.get('tz')).toBe('-180');
    expect(q.get('downsample')).toBe('240');
    expect(q.get('start_time')).toBe('1797451200');
  });

  it('WEB-586-02 sem `agg` (tabela de leituras, CSV, tendência da pressão) o pedido é o de antes', async () => {
    await fetchTelemetryHistory({ deviceId: 'estacao-exemplo-01', startDate: new Date(1e12), endDate: new Date(1e12 + 1e6), limit: 50 });
    const q = urlPedida().searchParams;
    expect(q.has('agg')).toBe(false);
    expect(q.has('tz')).toBe(false);
  });

  it('WEB-586-03 `agg` sem período não é enviado; fuso zero ou inválido também não', async () => {
    await fetchTelemetryHistory({ deviceId: 'estacao-exemplo-01', limit: 1, agg: true, tzMinutes: -180 });
    expect(urlPedida().searchParams.has('agg')).toBe(false);
    fetchMock.mockClear();
    await fetchTelemetryHistory({ deviceId: 'x', startDate: new Date(1e12), endDate: new Date(1e12 + 1e6), agg: true, tzMinutes: 0 });
    expect(urlPedida().searchParams.get('agg')).toBe('auto');
    expect(urlPedida().searchParams.has('tz')).toBe(false);
    fetchMock.mockClear();
    await fetchTelemetryHistory({ deviceId: 'x', startDate: new Date(1e12), endDate: new Date(1e12 + 1e6), agg: true, tzMinutes: null });
    expect(urlPedida().searchParams.has('tz')).toBe(false);
  });

  it('WEB-586-04 fuso em minutos: só múltiplos de 15 entre UTC-12 e UTC+14', () => {
    expect(timezoneMinutes(-3)).toBe(-180);
    expect(timezoneMinutes(5.75)).toBe(345);
    expect(timezoneMinutes(0)).toBe(0);
    expect(timezoneMinutes(14)).toBe(840);
    for (const ruim of [Number.NaN, Number.POSITIVE_INFINITY, -13, 15, 1.1]) expect(timezoneMinutes(ruim)).toBeNull();
  });

  it('WEB-586-05 o gráfico grande e o gráfico rápido pedem pontos resumidos; a tabela de leituras não', () => {
    const card = semComentarios(src('features/telemetry/components/TelemetryChartCard.tsx'));
    expect(card).toMatch(/downsample: CHART_AGG_POINTS,\s*agg: true,\s*tzMinutes: timezoneMinutes\(tzOffset\)/);
    const rapido = semComentarios(src('features/telemetry/components/SensorQuickChartDialog.tsx'));
    expect(rapido).toMatch(/agg: true,\s*tzMinutes: timezoneMinutes\(timezoneOffset\)/);
    expect(semComentarios(src('features/telemetry/components/TelemetryReadingsTable.tsx'))).not.toMatch(/\bagg:/);
    expect(semComentarios(src('features/telemetry/hooks/usePressureTrend.ts'))).not.toMatch(/\bagg:/);
    expect(CHART_AGG_POINTS).toBeLessThanOrEqual(400);
  });
});

describe('DATA-01 leitura da resposta', () => {
  it('WEB-586-06 ponto resumido: média no valor, `agg` com n, mínimas e máximas', () => {
    const m = parseTelemetryItem(ponto(1797451200, 51.25, 49, 53));
    expect(m.soilMoisture).toBe(51.25);
    expect(m.timestamp.toISOString()).toBe('2026-12-16T20:00:00.000Z');
    expect(m.agg).toEqual({ n: 30, min: { soil_moisture: 49, air_temp: 21.9 }, max: { soil_moisture: 53, air_temp: 23.1 } });
    expect(m.ahtOk).toBe(true);
    expect(m.soilFault).toBe(false);
  });

  it('WEB-586-07 leitura comum (Lambda antiga ou período curto) não tem `agg`', () => {
    const { agg: _fora, ...bruta } = ponto(1797451200, 51, 51, 51);
    expect(parseTelemetryItem(bruta).agg).toBeNull();
  });

  it('WEB-586-08 `agg` malformado é ignorado em vez de quebrar o gráfico', () => {
    for (const ruim of [null, 'x', 5, [], { n: 0 }, { n: -3, min: {} }, { n: 'abc' }]) expect(parseTelemetryAgg(ruim)).toBeNull();
    expect(parseTelemetryAgg({ n: 4, min: { soil_moisture: '48.5', 'chave com espaço': 1, aninhado: { a: 1 }, nan: 'NaN' }, max: 'x' }))
      .toEqual({ n: 4, min: { soil_moisture: 48.5 }, max: {} });
  });

  it('WEB-586-09 sensor sem leitura válida no intervalo vira lacuna na linha (solo em falha, ar em falha)', () => {
    const soloFora = parseTelemetryItem({ timestamp: 1797451200, sensors: { soil_fault: true, air_temp: 22 }, sys: { aht_ok: true }, agg: { n: 30, min: {}, max: {} } });
    expect(soilConf.isValidSample(soloFora)).toBe(false);
    expect(tempConf.isValidSample(soloFora)).toBe(true);
    const arFora = parseTelemetryItem({ timestamp: 1797451200, sensors: { soil_moisture: 40 }, sys: { aht_ok: false }, agg: { n: 30, min: {}, max: {} } });
    expect(tempConf.isValidSample(arFora)).toBe(false);
    expect(soilConf.isValidSample(arFora)).toBe(true);
  });

  it('WEB-586-10 resposta inteira: modo e tamanho do intervalo; sem o bloco = caminho antigo (null)', () => {
    const r = parseTelemetryHistoryResponse({
      data: [ponto(1797451200, 51, 49, 53)], count: 1, raw_scanned_count: 2888, downsampled: true,
      agg: { mode: 'rollup', bucket_s: 900, res_s: 900, days: 2, tail_raw: 61, tz_min: -180 },
    });
    expect(r.agg).toEqual({ mode: 'rollup', bucketS: 900 });
    expect(r.rawScannedCount).toBe(2888);
    expect(parseTelemetryHistoryResponse({ data: [] }).agg).toBeNull();
    expect(parseTelemetryAggMeta({ mode: 'outro', bucket_s: 900 })).toBeNull();
    expect(parseTelemetryAggMeta({ mode: 'raw', bucket_s: 0 })).toEqual({ mode: 'raw', bucketS: 0 });
    expect(parseTelemetryAggMeta({ mode: 'raw', bucket_s: -5 })).toEqual({ mode: 'raw', bucketS: 0 });
  });
});

describe('DATA-01 o que o gráfico mostra', () => {
  it('WEB-586-11 períodos: 6 h, 24 h, 7, 30 dias, 1 ano e calendário; 1 ano cabe no teto do servidor', () => {
    expect(CHART_PRESETS.map((p) => p.key)).toEqual(['6h', '24h', '7d', '30d', '1a', 'custom']);
    expect(presetWindowMs('24h')).toBe(86_400_000);
    expect(presetWindowMs('30d')).toBe(30 * 86_400_000);
    expect(presetWindowMs('1a')).toBe(365 * 86_400_000);
    expect(presetWindowMs('custom')).toBeNull();
    expect(365).toBeLessThanOrEqual(MAX_CHART_WINDOW_DAYS);
    expect(new Set(CHART_PRESETS.map((p) => p.short)).size).toBe(CHART_PRESETS.length);
    for (const p of CHART_PRESETS) expect(p.short.length).toBeLessThanOrEqual(5); // cabem numa linha no celular
  });

  it('WEB-586-12 calendário: período acima de 400 dias é recusado antes de consultar', () => {
    const fim = new Date('2026-12-17T00:00:00Z');
    expect(exceedsMaxWindow(new Date(fim.getTime() - 400 * 86_400_000), fim)).toBe(false);
    expect(exceedsMaxWindow(new Date(fim.getTime() - 400 * 86_400_000 - 1000), fim)).toBe(true);
    expect(src('features/telemetry/components/TelemetryChartCard.tsx')).toContain('Período grande demais: escolha até ${MAX_CHART_WINDOW_DAYS} dias.');
  });

  it('WEB-586-13 nome do intervalo de cada ponto', () => {
    expect([60, 120, 900, 1800, 3600, 21600, 86400, 172800, 604800].map(bucketLabel))
      .toEqual(['1 min', '2 min', '15 min', '30 min', '1 h', '6 h', '1 dia', '2 dias', '7 dias']);
    expect(bucketLabel(0)).toBe('');
    expect(bucketLabel(Number.NaN)).toBe('');
  });

  it('WEB-586-14 frase da cobertura diz de quanto tempo é cada ponto; sem resumo continua a de antes', () => {
    expect(coverageSentence({ rawScannedCount: 2888, partialWindow: false, downsampled: true, bucketS: 900 }, 97))
      .toBe('Mostrando 97 pontos, cada um com a média de 15 min, que resumem 2.888 leituras deste período.');
    expect(coverageSentence({ rawScannedCount: 800, partialWindow: false, downsampled: true, bucketS: 0 }, 200))
      .toBe('Mostrando 200 pontos que resumem 800 leituras deste período.');
    expect(coverageSentence({ rawScannedCount: 24, partialWindow: false, downsampled: false, bucketS: 0 }, 24))
      .toBe('Mostrando todas as 24 leituras deste período.');
  });

  it('WEB-586-15 mínima e máxima são as reais do intervalo, não as das médias', () => {
    const itens = [ponto(1000, 50, 48, 52), ponto(1900, 60, 41, 61), ponto(2800, 55, 55, 77)].map(parseTelemetryItem);
    const st = seriesStats(itens, soilConf.isValidSample, soilConf.getter, 'soil');
    expect(st).toEqual({ last: 55, min: 41, avg: 55, max: 77, validCount: 3 });
    expect(aggRange(itens[1], 'soil')).toEqual({ min: 41, max: 61, n: 30 });
    expect(aggRange(itens[1], 'uv')).toBeNull();          // sensor sem extremos no ponto
    expect(aggRange(itens[1], 'inexistente')).toBeNull();
  });

  it('WEB-586-16 média pesa cada ponto pelo número de leituras que ele resume', () => {
    const itens = [ponto(1000, 10, 10, 10, 30), ponto(1900, 50, 50, 50, 3)].map(parseTelemetryItem);
    expect(seriesStats(itens, soilConf.isValidSample, soilConf.getter, 'soil').avg).toBeCloseTo((10 * 30 + 50 * 3) / 33, 6);
    // leituras comuns (sem `agg`): média simples, como antes
    const brutas = [{ timestamp: 1, sensors: { soil_moisture: 10 } }, { timestamp: 2, sensors: { soil_moisture: 50 } }].map(parseTelemetryItem);
    expect(seriesStats(brutas, soilConf.isValidSample, soilConf.getter, 'soil')).toEqual({ last: 50, min: 10, avg: 30, max: 50, validCount: 2 });
  });

  it('WEB-586-17 série sem nenhuma leitura válida: tudo vazio (o quadrinho mostra "sem leitura válida")', () => {
    const itens = [parseTelemetryItem({ timestamp: 1, sensors: { soil_fault: true } })];
    expect(seriesStats(itens, soilConf.isValidSample, soilConf.getter, 'soil')).toEqual({ last: null, min: null, avg: null, max: null, validCount: 0 });
  });

  it('WEB-586-18 gráfico rápido de 24 h usa os mesmos extremos reais', () => {
    const itens = [ponto(1000, 50, 48, 52), ponto(1900, 60, 41, 61)].map(parseTelemetryItem);
    const st = quickChartStats(itens, soilConf.isValidSample, soilConf.getter, (i) => aggRange(i, 'soil'));
    expect(st).toEqual({ count: 2, min: 41, max: 61, avg: 55 });
    expect(quickChartStats(itens, soilConf.isValidSample, soilConf.getter)).toEqual({ count: 2, min: 50, max: 60, avg: 55 });
  });

  it('WEB-586-19 toda série do gráfico tem o seu campo no resumo do servidor', () => {
    expect(Object.keys(AGG_FIELD_BY_SERIES).sort()).toEqual(SENSOR_SERIES.map((s) => s.key).sort());
    expect(new Set(Object.values(AGG_FIELD_BY_SERIES)).size).toBe(SENSOR_SERIES.length);
  });

  it('WEB-586-21 período de meses: eixo e frase "De … até …" mostram o ano e dispensam a hora', () => {
    const DIA = 86_400_000;
    const t = Date.UTC(2026, 11, 17, 23, 56); // 17/12/2026 20:56 na estação (UTC-3)
    expect(formatSpanMoment(t - 365 * DIA, -3, 365 * DIA)).toBe('17/12/2025');
    expect(formatSpanMoment(t, -3, 365 * DIA)).toBe('17/12/2026');
    expect(formatSpanMoment(t, -3, 7 * DIA)).toBe('17/12 20:56');
    expect(formatAxisTime(t, -3, 365 * DIA)).toBe('17/12/26');
    expect(formatAxisTime(t, -3, 30 * DIA)).toBe('17/12\n20:56');
    // virada do ano no fuso da estação: 01/01/2027 02:30Z ainda é 31/12/2026 em UTC-3
    expect(formatSpanMoment(Date.UTC(2027, 0, 1, 2, 30), -3, 365 * DIA)).toBe('31/12/2026');
    const card = semComentarios(src('features/telemetry/components/TelemetryChartCard.tsx'));
    expect(card).toMatch(/formatSpanMoment\(\s*coverageMeta\.coveredStartTs \* 1000/);
  });

  it('WEB-586-22 com 400 pontos pedidos, 1 ano cabe em pontos de 1 dia e 7 dias em pontos de 30 min', () => {
    // mesma escada do servidor (AGG_ROLLUP_LADDER da GetTelemetry 5.31.0)
    const escada = [900, 1800, 3600, 7200, 10800, 21600, 43200, 86400, 172800, 604800];
    const intervalo = (dias: number) => escada.find((b) => Math.ceil((dias * 86_400) / b) <= CHART_AGG_POINTS);
    expect(CHART_AGG_POINTS).toBe(400);
    expect(intervalo(1)).toBe(900);
    expect(intervalo(7)).toBe(1800);
    expect(intervalo(30)).toBe(7200);
    expect(intervalo(365)).toBe(86400);
    expect(intervalo(MAX_CHART_WINDOW_DAYS)).toBe(86400);
  });

  it('WEB-586-20 a tela não fala a língua do servidor (resumo de 15 min sim; rollup, bucket, DynamoDB não)', () => {
    const telas = semComentarios(src('features/telemetry/components/TelemetryChartCard.tsx'))
      + semComentarios(src('features/telemetry/components/SensorQuickChartDialog.tsx'));
    expect(telas).not.toMatch(/rollup|DynamoDB|\bbucket\b/i);
  });
});
