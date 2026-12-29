/**
 * Web v5.90.0 — WEB-SENSOR-RANGE-01: número absurdo num sensor (lixo de memória ou de gravação, como
 * 3,4E+38, o maior float do ESP32) é leitura inválida em TODOS os sensores: fica "sem leitura" nos
 * cartões e fora dos gráficos, nunca estica o eixo nem vira "100 %" ou "chuva detectada".
 *
 * Por que agora: a GetTelemetry 5.34.0 (TEL-BIGNUM-01) deixa de responder 500 para leitura com número
 * de módulo 1E+28 ou maior e passa a entregar o valor como veio. O site tem de aguentar.
 */
import { describe, expect, it } from 'vitest';
import { SENSOR_SERIES } from '../features/telemetry/components/TelemetryChartCard';
import { UV_INDEX_MAX, withinRangeOrNull } from '../features/telemetry/model/sensorPlausibility';
import { parseTelemetryItem } from '../features/telemetry/model/telemetry.schema';

const ABSURDOS = [3.4e38, -3.4e38, 1e28, -1e120, 1e308, Number.POSITIVE_INFINITY, Number.NaN] as const;
const CAMPOS = ['soil_moisture', 'air_temp', 'air_humidity', 'pressure_hpa', 'light_level', 'rain_pct', 'rain_raw', 'uv_index'] as const;

function leitura(sensors: Record<string, unknown> = {}, sys: Record<string, unknown> = {}) {
  return {
    timestamp: 1_797_000_000,
    sensors: {
      air_temp: 24.5,
      air_humidity: 61,
      soil_moisture: 42,
      soil_raw: 2100,
      rain_raw: 4000,
      uv_index: 3.2,
      light_level: 55,
      pressure_hpa: 1013.2,
      ...sensors,
    },
    sys: { aht_ok: true, sd_ok: true, rtc_ok: true, ...sys },
  };
}

/** O que o gráfico desenharia para esta leitura: um número por série válida. */
function pontosDoGrafico(item: Record<string, unknown>): Record<string, number> {
  const model = parseTelemetryItem(item);
  const out: Record<string, number> = {};
  for (const serie of SENSOR_SERIES) if (serie.isValidSample(model)) out[serie.key] = serie.getter(model);
  return out;
}

describe('WEB-SENSOR-RANGE-01: número absurdo num sensor é leitura inválida', () => {
  it('leitura normal: todas as séries têm ponto, dentro da faixa de cada uma', () => {
    const pontos = pontosDoGrafico(leitura());
    expect(Object.keys(pontos).sort()).toEqual(SENSOR_SERIES.map((s) => s.key).sort());
    for (const v of Object.values(pontos)) expect(Math.abs(v)).toBeLessThanOrEqual(1100);
  });

  it.each(ABSURDOS.map((n) => [String(n), n] as const))(
    'todos os sensores com %s: nenhum ponto vai para o gráfico',
    (_nome, absurdo) => {
      const sensors = Object.fromEntries(CAMPOS.map((c) => [c, absurdo]));
      expect(pontosDoGrafico(leitura(sensors))).toEqual({});
      // o mesmo com o firmware dizendo que o sensor do ar falhou
      expect(pontosDoGrafico(leitura(sensors, { aht_ok: false }))).toEqual({});
    },
  );

  it.each(CAMPOS.flatMap((c) => [[c, 3.4e38] as const, [c, -1e120] as const]))(
    'só %s com %s: os outros sensores continuam valendo e nenhum ponto sai da faixa física',
    (campo, absurdo) => {
      const pontos = pontosDoGrafico(leitura({ [campo]: absurdo }));
      for (const [serie, v] of Object.entries(pontos)) {
        expect(Number.isFinite(v), serie).toBe(true);
        expect(Math.abs(v), serie).toBeLessThanOrEqual(1100);
      }
      // o solo não depende de nenhum outro campo (a chuva e o ar dependem dos seus pares)
      if (campo !== 'soil_moisture') expect(pontos.soil).toBe(42);
    },
  );

  it('luz, chuva e UV absurdos ficam sem leitura (antes viravam a borda da faixa)', () => {
    const lixo = parseTelemetryItem(leitura({ light_level: 3.4e38, uv_index: 3.4e38, rain_pct: -1e120 }));
    expect(lixo.lightLevel).toBeNull();
    expect(lixo.uvIndex).toBeNull();
    expect(lixo.rainPct).toBeNull();
  });

  it('chuva: lixo no ADC nunca vira "chuva detectada"', () => {
    // sem `rain_pct`, a porcentagem vem do `rain_raw`: −1E+120 dava 100 % e "chuva detectada"
    const semPct = parseTelemetryItem(leitura({ rain_raw: -1e120 }));
    expect(semPct.rainRaw).toBeNull();
    expect(semPct.rainPct).toBeNull();
    expect(semPct.rainDetected).toBe(false);
    const acimaDoAdc = parseTelemetryItem(leitura({ rain_raw: 3.4e38 }));
    expect(acimaDoAdc.rainPct).toBeNull();
    expect(acimaDoAdc.rainDetected).toBe(false);
    // `rain_pct` impossível não cai no cálculo pelo `rain_raw` bom: a leitura da chuva inteira é suspeita
    const pctLixo = parseTelemetryItem(leitura({ rain_pct: 3.4e38, rain_raw: 1500 }));
    expect(pctLixo.rainPct).toBeNull();
    expect(pctLixo.rainDetected).toBe(false);
    // a marca explícita da estação continua mandando
    expect(parseTelemetryItem(leitura({ rain_raw: -1e120, rain_detected: true })).rainDetected).toBe(true);
  });

  it('chuva de verdade continua igual: seco, molhado e porcentagem explícita', () => {
    expect(parseTelemetryItem(leitura({ rain_raw: 4095 })).rainPct).toBe(0);
    const molhado = parseTelemetryItem(leitura({ rain_raw: 1500 }));
    expect(molhado.rainPct).toBe(100);
    expect(molhado.rainDetected).toBe(true);
    expect(parseTelemetryItem(leitura({ rain_pct: 37.6, rain_raw: 4095 })).rainPct).toBe(38);
  });

  it('UV: o teto é o que o sensor consegue medir (3,3 V ÷ 0,1 = 33)', () => {
    expect(UV_INDEX_MAX).toBe(33);
    expect(parseTelemetryItem(leitura({ uv_index: 11.4 })).uvIndex).toBe(11.4);
    expect(parseTelemetryItem(leitura({ uv_index: 33 })).uvIndex).toBe(33);
    expect(parseTelemetryItem(leitura({ uv_index: 33.4 })).uvIndex).toBe(33);
    expect(parseTelemetryItem(leitura({ uv_index: 5000 })).uvIndex).toBeNull();
  });

  it('ar absurdo: o sensor é marcado com falha, com aviso, e o solo segue normal', () => {
    const model = parseTelemetryItem(leitura({ air_temp: 3.4e38 }));
    expect(model.ahtOk).toBe(false);
    expect(model.hardwareAlerts.join(' ')).toContain('leitura impossível');
    expect(model.soilMoisture).toBe(42);
  });

  it('a regra da faixa: dentro vale, na folga é limitado, fora ou não finito é nulo', () => {
    expect(withinRangeOrNull(55, 0, 100, 1)).toBe(55);
    expect(withinRangeOrNull(100.9, 0, 100, 1)).toBe(100);
    expect(withinRangeOrNull(-1, 0, 100, 1)).toBe(0);
    expect(withinRangeOrNull(101.1, 0, 100, 1)).toBeNull();
    expect(withinRangeOrNull(Number.NaN, 0, 100, 1)).toBeNull();
    expect(withinRangeOrNull(Number.NEGATIVE_INFINITY, 0, 100)).toBeNull();
    expect(withinRangeOrNull(null, 0, 100)).toBeNull();
    expect(withinRangeOrNull(undefined, 0, 100)).toBeNull();
  });
});
