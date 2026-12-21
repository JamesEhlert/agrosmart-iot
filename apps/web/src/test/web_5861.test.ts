/**
 * Testes da 5.86.1 (DATA-QUAL-01): leitura fisicamente impossível fica fora dos gráficos e das médias.
 * Os cards de mínima/máxima de 30 dias e 1 ano mostravam 0 %, 0,0 °C, 149,8 °C e −29,6 °C: o firmware marcava
 * como válidas leituras do AHT20 que falharam (FW-AHT-ZERO-01). A mesma faixa vale na TelemetryRollup 5.1.0 e na
 * GetTelemetry 5.32.0; o último teste confere os números contra os dois arquivos Python.
 */
import { describe, expect, it } from 'vitest';

import { SENSOR_SERIES } from '../features/telemetry/components/TelemetryChartCard';
import { aggRange, seriesStats } from '../features/telemetry/model/chartAgg';
import { quickChartStats } from '../features/telemetry/model/quickChart';
import {
  AIR_TEMP_MAX_C,
  AIR_TEMP_MIN_C,
  isAggExtremePlausible,
  isAirHumidityPlausible,
  isAirTempPlausible,
  isSoilRawPlausible,
} from '../features/telemetry/model/sensorPlausibility';
import { SOIL_RAW_MAX_VALID, SOIL_RAW_MIN_VALID } from '../features/telemetry/model/soilReading';
import { parseTelemetryItem } from '../features/telemetry/model/telemetry.schema';
import { readLambdaFile } from './repoFiles';

const conf = (key: string) => SENSOR_SERIES.find((s) => s.key === key)!;
const soil = conf('soil');
const temp = conf('temp');
const hum = conf('air_hum');
const pressure = conf('pressure');

const leitura = (sensors: Record<string, unknown>, sys: Record<string, unknown> = { aht_ok: true }) =>
  parseTelemetryItem({
    device_id: 'estacao-exemplo-01',
    timestamp: 1797451200,
    sensors: { soil_moisture: 41, soil_raw: 2400, air_temp: 24.5, air_humidity: 62, pressure_hpa: 1007.2, ...sensors },
    sys,
  });

describe('DATA-QUAL-01 leitura do ar impossível', () => {
  it('WEB-5861-01 falha do AHT que chegou como 0,0 °C e 0 % com aht_ok=true sai dos gráficos, com aviso próprio', () => {
    const t = leitura({ air_temp: 0, air_humidity: 0 });
    expect(t.ahtOk).toBe(false);
    expect(temp.isValidSample(t)).toBe(false);
    expect(hum.isValidSample(t)).toBe(false);
    // o resto da leitura continua valendo
    expect(soil.isValidSample(t)).toBe(true);
    expect(pressure.isValidSample(t)).toBe(true);
    expect(t.hardwareAlerts.join(' ')).toContain('leitura impossível');
    expect(t.hardwareAlerts.join(' ')).not.toContain('(AHT I2C) com falha de leitura');
  });

  it('WEB-5861-02 149,8 °C, −29,6 °C, 70,1 °C e umidade 0 % ou acima de 100 % são impossíveis', () => {
    for (const s of [
      { air_temp: 149.8, air_humidity: 99.9 },
      { air_temp: -29.6, air_humidity: 40 },
      { air_temp: 70.1, air_humidity: 30 },
      { air_temp: 22, air_humidity: 0 },
      { air_temp: 22, air_humidity: 100.5 },
    ]) {
      const t = leitura(s);
      expect(temp.isValidSample(t), JSON.stringify(s)).toBe(false);
      expect(hum.isValidSample(t), JSON.stringify(s)).toBe(false);
    }
  });

  it('WEB-5861-03 valores raros mas reais continuam: 0,0 °C com umidade, limites −20/70 °C, 100 % de umidade', () => {
    for (const s of [
      { air_temp: 0, air_humidity: 85 },
      { air_temp: AIR_TEMP_MIN_C, air_humidity: 90 },
      { air_temp: AIR_TEMP_MAX_C, air_humidity: 10 },
      { air_temp: 18, air_humidity: 100 },
    ]) {
      const t = leitura(s);
      expect(t.ahtOk, JSON.stringify(s)).toBe(true);
      expect(t.hardwareAlerts).toEqual([]);
    }
  });

  it('WEB-5861-04 AHT já em falha (aht_ok=false) mantém o aviso de sempre; pacote sem campos de ar não vira alerta', () => {
    expect(leitura({ air_temp: 0, air_humidity: 0 }, { aht_ok: false }).hardwareAlerts.join(' ')).toContain('(AHT I2C) com falha de leitura');
    const semAr = parseTelemetryItem({ device_id: 'estacao-exemplo-01', timestamp: 1797451200, sensors: { soil_moisture: 41 }, sys: {} });
    expect(semAr.ahtOk).toBe(true);
    expect(semAr.hardwareAlerts).toEqual([]);
  });
});

describe('DATA-QUAL-01 solo com o ADC no teto ou no chão', () => {
  it('WEB-5861-05 soil_raw 4095 (fora da terra) ou 12 (cabo solto) sem soil_fault = falha do solo', () => {
    expect(soil.isValidSample(leitura({ soil_raw: 4095, soil_moisture: 0 }))).toBe(false);
    expect(soil.isValidSample(leitura({ soil_raw: 12, soil_moisture: 100 }))).toBe(false);
    expect(soil.isValidSample(leitura({ soil_raw: SOIL_RAW_MAX_VALID }))).toBe(true);
    expect(soil.isValidSample(leitura({ soil_raw: SOIL_RAW_MIN_VALID }))).toBe(true);
    expect(soil.isValidSample(leitura({ soil_raw: undefined }))).toBe(true); // firmware antigo, sem soil_raw
    expect(isSoilRawPlausible(null)).toBe(true);
  });
});

describe('DATA-QUAL-01 resumos gravados antes do reprocessamento', () => {
  const ponto = (avg: number, min: number, max: number, n = 96) =>
    parseTelemetryItem({
      device_id: 'estacao-exemplo-01',
      timestamp: 1797451200,
      sensors: { air_temp: avg, air_humidity: 60 },
      sys: { aht_ok: true },
      agg: { n, min: { air_temp: min, air_humidity: 55 }, max: { air_temp: max, air_humidity: 65 } },
    });

  it('WEB-5861-06 extremo impossível do resumo vira null; o ponto entra pela média com o mesmo peso', () => {
    const ruim = ponto(21, -29.6, 149.8);
    expect(aggRange(ruim, 'temp')).toEqual({ min: null, max: null, n: 96 });
    expect(aggRange(ruim, 'air_hum')).toEqual({ min: 55, max: 65, n: 96 });
    const bom = ponto(25, 18, 31, 32);
    const st = seriesStats([ruim, bom], temp.isValidSample, temp.getter, 'temp');
    expect(st.min).toBe(18);
    expect(st.max).toBe(31);
    expect(st.avg).toBeCloseTo((21 * 96 + 25 * 32) / 128, 6);
    const q = quickChartStats([ruim, bom], temp.isValidSample, temp.getter, (i) => aggRange(i, 'temp'));
    expect([q.min, q.max]).toEqual([18, 31]);
    expect(q.avg).toBeCloseTo(st.avg!, 6);
  });

  it('WEB-5861-07 só o extremo ruim cai; o bom continua (mínima 0 % de umidade, máxima real)', () => {
    const p = parseTelemetryItem({
      device_id: 'estacao-exemplo-01', timestamp: 1797451200, sensors: { air_temp: 22, air_humidity: 58 }, sys: { aht_ok: true },
      agg: { n: 30, min: { air_temp: 19.5, air_humidity: 0 }, max: { air_temp: 24, air_humidity: 71 } },
    });
    expect(aggRange(p, 'air_hum')).toEqual({ min: null, max: 71, n: 30 });
    expect(aggRange(p, 'temp')).toEqual({ min: 19.5, max: 24, n: 30 });
    expect(isAggExtremePlausible('soil_moisture', 0)).toBe(true); // solo 0 % pode ser real (seco)
  });
});

describe('DATA-QUAL-01 mesma faixa no site e nas duas Lambdas', () => {
  const num = (src: string, nome: string) => {
    const m = new RegExp(`^${nome}\\s*=\\s*(-?[0-9.]+)`, 'm').exec(src);
    if (!m) throw new Error(`${nome} não encontrado`);
    return Number(m[1]);
  };
  it('WEB-5861-08 TelemetryRollup 5.1.0 e GetTelemetry 5.32.0 usam os mesmos limites do site', () => {
    const rollup = readLambdaFile('AgroSmart_V5_TelemetryRollup/AgroSmart_V5_TelemetryRollup.py');
    const tel = readLambdaFile('AgroSmart_V5_GetTelemetry/AgroSmart_V5_GetTelemetry.py');
    expect([num(rollup, 'AIR_TEMP_MIN_C'), num(rollup, 'AIR_TEMP_MAX_C')]).toEqual([AIR_TEMP_MIN_C, AIR_TEMP_MAX_C]);
    expect([num(tel, 'AGG_AIR_TEMP_MIN_C'), num(tel, 'AGG_AIR_TEMP_MAX_C')]).toEqual([AIR_TEMP_MIN_C, AIR_TEMP_MAX_C]);
    expect([num(rollup, 'SOIL_RAW_MIN_VALID'), num(rollup, 'SOIL_RAW_MAX_VALID')]).toEqual([SOIL_RAW_MIN_VALID, SOIL_RAW_MAX_VALID]);
    expect([num(tel, 'AGG_SOIL_RAW_MIN_VALID'), num(tel, 'AGG_SOIL_RAW_MAX_VALID')]).toEqual([SOIL_RAW_MIN_VALID, SOIL_RAW_MAX_VALID]);
    expect(rollup).toMatch(/0\.0 < hum <= 100\.0/);
    expect(tel).toMatch(/0\.0 < hum <= 100\.0/);
    expect(isAirHumidityPlausible(0)).toBe(false);
    expect(isAirHumidityPlausible(100)).toBe(true);
    expect(isAirTempPlausible(Number.NaN)).toBe(false);
  });
});
