/**
 * Testes da 5.67.0 (SENS-01 / SENS-02 / FEAT-05): pressão do ar do BMP280 (firmware 5.31.0+),
 * tendência de 3 h, aviso de chuva provável (estação x previsão da Open-Meteo), avisos do
 * sensor de ar novo, série no gráfico e coluna no CSV.
 */
import { readFileSync } from 'node:fs';
import { resolve } from 'node:path';
import { describe, expect, it } from 'vitest';
import { parseTelemetryItem } from '../features/telemetry/model/telemetry.schema';
import {
  assessRainRisk,
  classifyPressureTrend,
  computePressureDelta3h,
  describePressureTrend,
  formatPressureDelta,
  median,
  trendWindow,
} from '../features/telemetry/model/pressureTrend';
import { parseNextHours } from '../features/weather/api/weatherApi';
import { buildNotifications } from '../features/notifications/model/notifications';
import { stationHasBarometer } from '../features/telemetry/components/SensorSummaryGrid';
import { buildTelemetryCsv, CSV_HEADER } from '../features/telemetry/model/readingsQuery';
import { CHART_SERIES_COLORS } from '../features/telemetry/components/TelemetryChartCard';

const raiz = resolve(__dirname, '..');
const src = (p: string) => readFileSync(resolve(raiz, p), 'utf8').replace(/\r\n/g, '\n');

const NOW = Date.parse('2026-12-08T21:00:00.000Z');
const MIN = 60_000;
const H = 3_600_000;

function item(extra: { sensors?: Record<string, unknown>; sys?: Record<string, unknown>; ts?: number } = {}) {
  return parseTelemetryItem({
    device_id: 'D1',
    timestamp: Math.floor((extra.ts ?? NOW) / 1000),
    sensors: { air_temp: 22.3, air_humidity: 50, soil_moisture: 10, light_level: 17, uv_index: 0, rain_raw: 4095, ...extra.sensors },
    sys: { fw: '5.31.0', ...extra.sys },
  });
}

const reading = (pressureHpa: number | null, ms: number) => ({ pressureHpa, timestamp: new Date(ms) });

describe('WEB-5670 leitura da pressão e avisos do sensor de ar', () => {
  it('WEB-5670-01 lê sensors.pressure_hpa com 2 casas; fora de 300..1100 vira null', () => {
    expect(item({ sensors: { pressure_hpa: 1011.304 } }).pressureHpa).toBe(1011.3);
    expect(item({ sensors: { pressure_hpa: '1011.55' } }).pressureHpa).toBe(1011.55);
    expect(item({ sensors: { pressure_hpa: 250 } }).pressureHpa).toBeNull();
    expect(item({ sensors: { pressure_hpa: 1200 } }).pressureHpa).toBeNull();
    expect(item().pressureHpa).toBeNull(); // firmware antigo
    expect(item().bmpErrors).toBe(0);
  });

  it('WEB-5670-02 barômetro sem leitura + bmp_err gera aviso próprio; com leitura, não', () => {
    const falho = item({ sys: { bmp_err: 4 } });
    expect(falho.hardwareAlerts.some((a) => a.includes('BMP280'))).toBe(true);
    const ok = item({ sensors: { pressure_hpa: 1011 }, sys: { bmp_err: 4 } });
    expect(ok.hardwareAlerts.some((a) => a.includes('BMP280'))).toBe(false);
  });

  it('WEB-5670-03 umidade parada e AHT x BMP discordando viram avisos (SENS-02)', () => {
    const t = item({ sensors: { pressure_hpa: 1011 }, sys: { aht_hum_frozen: 1, aht_drift: 1 } });
    expect(t.hardwareAlerts.some((a) => a.includes('Umidade do ar parada'))).toBe(true);
    expect(t.hardwareAlerts.some((a) => a.includes('discordam'))).toBe(true);
    expect(item({ sensors: { pressure_hpa: 1011 } }).hardwareAlerts).toEqual([]);
  });

  it('WEB-5670-04 card de pressão só com barômetro (pressão válida ou falha do BMP nesta sessão)', () => {
    expect(stationHasBarometer(item({ sensors: { pressure_hpa: 1011 } }))).toBe(true);
    expect(stationHasBarometer(item({ sys: { bmp_err: 1 } }))).toBe(true);
    expect(stationHasBarometer(item())).toBe(false);
    expect(stationHasBarometer(null)).toBe(false);
  });
});

describe('WEB-5670 tendência de 3 h', () => {
  it('WEB-5670-05 janela pedida: 20 min centrados em agora - 3 h', () => {
    const w = trendWindow(NOW);
    expect(w.startMs).toBe(NOW - 3 * H - 10 * MIN);
    expect(w.endMs).toBe(NOW - 3 * H + 10 * MIN);
  });

  it('WEB-5670-06 delta = agora - mediana de ~3 h atrás (um pico isolado não engana)', () => {
    const cur = reading(1009.0, NOW - MIN);
    const old = [1011.1, 1011.2, 1011.4, 1030.0].map((p, i) => reading(p, NOW - MIN - 3 * H + i * MIN));
    expect(median([3, 1, 2])).toBe(2);
    expect(median([])).toBeNull();
    expect(computePressureDelta3h(cur, old, NOW)).toBe(-2.3); // 1009.0 - mediana 1011.3
  });

  it('WEB-5670-07 sem dado suficiente não inventa tendência', () => {
    const old = [1011, 1011, 1011].map((p, i) => reading(p, NOW - 3 * H + i * MIN));
    expect(computePressureDelta3h(reading(1010, NOW), old.slice(0, 2), NOW)).toBeNull(); // < 3 leituras
    expect(computePressureDelta3h(reading(null, NOW), old, NOW)).toBeNull(); // sem pressão agora
    expect(computePressureDelta3h(reading(1010, NOW - 16 * MIN), old, NOW)).toBeNull(); // leitura velha (> 15 min)
    const old14 = [1011, 1011, 1011].map((p, i) => reading(p, NOW - 14 * MIN - 3 * H + i * MIN));
    expect(computePressureDelta3h(reading(1010, NOW - 14 * MIN), old14, NOW)).toBe(-1); // ainda vale
    const longe = [1011, 1011, 1011].map((p, i) => reading(p, NOW - 5 * H + i * MIN));
    expect(computePressureDelta3h(reading(1010, NOW), longe, NOW)).toBeNull(); // fora da janela
    expect(computePressureDelta3h(null, old, NOW)).toBeNull();
  });

  it('WEB-5670-08 faixas: estável < 0,5; devagar < 1,6; normal < 3,6; rápido >= 3,6', () => {
    expect(classifyPressureTrend(null).kind).toBe('unknown');
    expect(classifyPressureTrend(0.4).kind).toBe('steady');
    expect(classifyPressureTrend(-0.4).kind).toBe('steady');
    expect(classifyPressureTrend(0.5).kind).toBe('rising_slow');
    expect(classifyPressureTrend(-1.5).kind).toBe('falling_slow');
    expect(classifyPressureTrend(-1.6).kind).toBe('falling');
    expect(classifyPressureTrend(3.5).kind).toBe('rising');
    expect(classifyPressureTrend(-3.6).kind).toBe('falling_fast');
    expect(classifyPressureTrend(4).kind).toBe('rising_fast');
  });

  it('WEB-5670-09 textos em pt-BR (vírgula e sinal de menos)', () => {
    expect(formatPressureDelta(-2.1)).toBe('−2,1 hPa em 3 h');
    expect(formatPressureDelta(1)).toBe('+1,0 hPa em 3 h');
    expect(formatPressureDelta(null)).toBe('');
    expect(describePressureTrend(classifyPressureTrend(-2.1))).toBe('Caindo · −2,1 hPa em 3 h');
    expect(describePressureTrend(classifyPressureTrend(null))).toContain('em cálculo');
  });
});

describe('WEB-5670 chuva provável (estação x Open-Meteo)', () => {
  it('WEB-5670-10 matriz do risco', () => {
    const r = (d: number | null, p: number | null) => assessRainRisk({ deltaHpa: d, next6hProbPct: p }).level;
    expect(r(-2, 60)).toBe('high');
    expect(r(-1.6, 50)).toBe('high');
    expect(r(-1.5, 90)).toBe('none'); // queda pequena: a maré atmosférica explica
    expect(r(-2, 40)).toBe('none');
    expect(r(-4, 30)).toBe('high');
    expect(r(-4, 10)).toBe('watch');
    expect(r(-4, null)).toBe('watch'); // sem previsão
    expect(r(2, 90)).toBe('none'); // subindo
    expect(r(null, 90)).toBe('none'); // sem barômetro: o aviso diário de chuva já cobre
  });

  it('WEB-5670-11 próximas 6 h da Open-Meteo: maior chance e soma; resposta ruim = null', () => {
    expect(parseNextHours({ precipitation_probability: [10, 55, 70, null, 20, 5, 99], precipitation: [0, 0.4, 1.2, null, 0, 0, 9] }))
      .toEqual({ hours: 6, maxProbPct: 70, sumMm: 1.6 });
    expect(parseNextHours(undefined)).toBeNull();
    expect(parseNextHours({ precipitation_probability: [] })).toBeNull();
    expect(parseNextHours([1, 2])).toBeNull();
  });

  it('WEB-5670-12 sininho: aviso forte, aviso de atenção e nada', () => {
    const device = { id: 'D1', isOnline: true, settings: { enableWeatherControl: true }, hasUpdateAvailable: false, state: { valveOpen: false } } as never;
    const forecast = (p: number) => ({ currentTemp: 22, currentWeatherCode: 3, todayMaxTemp: 26, todayMinTemp: 19, todayRainProb: 0, daily: [], next6h: { hours: 6, maxProbPct: p, sumMm: 1 } });
    const ids = (delta: number | null, p: number) =>
      buildNotifications({ device, telemetry: null, schedules: [], recentLogs: [], forecast: forecast(p), isDemo: true, nowMs: NOW, pressureDeltaHpa: delta });
    const high = ids(-2.4, 70).find((n) => n.id === 'state:prain:high');
    expect(high?.severity).toBe('warning');
    expect(high?.body).toContain('−2,4 hPa em 3 h');
    expect(high?.body).toContain('70%');
    expect(high?.body).toContain('previsão de chuva está ligada'); // v5.77.0 (UX-16): sem "IA climática"
    const watch = ids(-4, 10).find((n) => n.id === 'state:prain:watch');
    expect(watch?.severity).toBe('info');
    expect(watch?.body).toContain('Caiu 4,0 hPa em 3 h');
    expect(ids(-1, 90).some((n) => n.id.startsWith('state:prain'))).toBe(false);
    expect(ids(null, 90).some((n) => n.id.startsWith('state:prain'))).toBe(false);
  });
});

describe('WEB-5670 telas e contratos', () => {
  it('WEB-5670-13 CSV: Pressao_hPa no FIM (colunas antigas no mesmo lugar)', () => {
    expect(CSV_HEADER[CSV_HEADER.length - 1]).toBe('Pressao_hPa');
    expect(CSV_HEADER.indexOf('Luminosidade_Pct')).toBe(8);
    const line = buildTelemetryCsv([item({ sensors: { pressure_hpa: 1011.3 } })], -3).split('\r\n')[1];
    expect(line.endsWith(',1011.30')).toBe(true);
    const old = buildTelemetryCsv([item()], -3).split('\r\n')[1];
    expect(old.endsWith(',')).toBe(true);
  });

  it('WEB-5670-14 a previsão por hora vem na MESMA consulta (sem chamada nova)', () => {
    const api = src('features/weather/api/weatherApi.ts');
    expect(api).toContain('&hourly=precipitation_probability,precipitation&forecast_hours=${NEXT_HOURS}');
    expect(api.match(/fetch\(/g)?.length).toBe(1);
  });

  it('WEB-5670-15 Monitor e sininho dividem a consulta da tendência; luz continua sem barômetro', () => {
    expect(src('pages/MonitorPage.tsx')).toContain('usePressureTrend(selectedDevice?.id ?? null, telemetry)');
    expect(src('pages/MonitorPage.tsx')).toContain('id="sensores-agora"');
    expect(src('features/notifications/hooks/useNotifications.ts')).toContain('usePressureTrend(deviceId, telemetry)');
    const grid = src('features/telemetry/components/SensorSummaryGrid.tsx');
    expect(grid).toContain("} else if (capabilities.includes('light')) {");
    const hook = src('features/telemetry/hooks/usePressureTrend.ts');
    expect(hook).toContain("enabled: Boolean(deviceId) && hasPressure");
    expect(hook).toContain('refetchInterval: PRESSURE_TREND_REFRESH_MS');
  });

  it('WEB-5670-16 gráfico: série de pressão com eixo próprio e cor distinta', () => {
    const chart = src('features/telemetry/components/TelemetryChartCard.tsx');
    expect(chart).toContain("key: 'pressure'");
    expect(chart).toContain('yAxisIndex: useRightAxis && conf.ownAxis ? 1 : 0');
    expect(CHART_SERIES_COLORS.pressure).toBe('#D81B60');
  });

  // web 5.91.0 (WEB-BAT-01): a bateria entrou no card de saúde; os quadros de sensores continuam sem ela.
  it('WEB-5670-17 bateria não vira quadro de sensor', () => {
    for (const f of ['features/telemetry/components/SensorSummaryGrid.tsx', 'pages/MonitorPage.tsx']) {
      expect(src(f)).not.toMatch(/battery(V|Pct|Voltage)/);
    }
  });
});
