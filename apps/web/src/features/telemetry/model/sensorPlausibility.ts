/**
 * =====================================================================================
 * ARQUIVO: src/features/telemetry/model/sensorPlausibility.ts
 * PROJETO: AgroSmart Precision System (AgroSmart Precision IoT V5 — Web)
 * VERSÃO: v5.86.1 (DATA-QUAL-01)
 * PROPÓSITO: Faixa física plausível dos sensores. Uma leitura fora dela é leitura estragada, não clima.
 *
 *   Por que existe: os cards de mínima/máxima de 30 dias e 1 ano mostravam 0 %, 0,0 °C, 149,8 °C e
 *   −29,6 °C. O firmware marcava como válidas leituras do AHT20 que falharam (0,0 °C e 0 %, FW-AHT-ZERO-01)
 *   e não conferia o CRC do sensor (um byte corrompido no fio vira 149,8 °C).
 *
 *   As MESMAS regras estão na Lambda TelemetryRollup 5.1.0 (`extract_values`) e na GetTelemetry 5.32.0
 *   (`_agg_values`); o teste web_5861 confere os números contra os dois arquivos Python.
 *   - Ar: temperatura e umidade vêm da mesma leitura do AHT20. Se uma é impossível, as duas saem
 *     (no site: `telemetry.schema.ts` marca `ahtOk=false`; nos servidores: `air_plausible`).
 *     −20..70 °C: folga sobre o recorde de frio do Brasil (−14 °C) e sobre a caixa ao sol.
 *     Umidade 0 % ao ar livre não existe (é o "0/0" da falha); 100 % existe (orvalho, chuva).
 *   - Solo: `soil_raw` fora de 100..4080 = ADC no teto ou no chão (sensor fora da terra, saturado ou cabo
 *     solto); são os limites do `soil_fault` do firmware desde a 5.32.2. Sem `soil_raw` (firmware
 *     antigo) a leitura vale.
 *   Sem React: tudo testável.
 * =====================================================================================
 */

import { SOIL_RAW_MAX_VALID, SOIL_RAW_MIN_VALID } from './soilReading';

export const AIR_TEMP_MIN_C = -20;
export const AIR_TEMP_MAX_C = 70;

export function isAirTempPlausible(tempC: number | null | undefined): boolean {
  return typeof tempC === 'number' && Number.isFinite(tempC) && tempC >= AIR_TEMP_MIN_C && tempC <= AIR_TEMP_MAX_C;
}

export function isAirHumidityPlausible(humPct: number | null | undefined): boolean {
  return typeof humPct === 'number' && Number.isFinite(humPct) && humPct > 0 && humPct <= 100;
}

/**
 * web 5.90.0 (WEB-SENSOR-RANGE-01): faixa do que a estação consegue medir em luz, chuva e UV.
 * O firmware limita a luz e a chuva a 0..100 %, lê a chuva num ADC de 12 bits (0..4095) e calcula o
 * UV como tensão ÷ 0,1 com teto de 3,3 V (no máximo 33). Número fora disso não é clima: é lixo de
 * memória ou de gravação (o maior float do ESP32 é 3,4E+38). Antes o site prendia o valor na borda
 * da faixa (lixo virava "100 %" ou "chuva detectada") e o UV não tinha teto (esticava o gráfico).
 */
export const PERCENT_SENSOR_SLACK = 1;
export const RAIN_RAW_MAX_ADC = 4095;
export const UV_INDEX_MAX = 33;
export const UV_INDEX_SLACK = 0.5;

/**
 * Valor dentro da faixa (com uma folga pequena, de arredondamento) volta limitado à faixa;
 * fora dela, ou que não é número finito, volta `null` = leitura inválida, que as telas mostram
 * como "sem leitura" e os gráficos pulam.
 */
export function withinRangeOrNull(value: number | null | undefined, min: number, max: number, slack = 0): number | null {
  if (value === null || value === undefined || !Number.isFinite(value)) return null;
  if (value < min - slack || value > max + slack) return null;
  return Math.max(min, Math.min(max, value));
}

export function isSoilRawPlausible(soilRaw: number | null | undefined): boolean {
  if (soilRaw === null || soilRaw === undefined) return true;
  return Number.isFinite(soilRaw) && soilRaw >= SOIL_RAW_MIN_VALID && soilRaw <= SOIL_RAW_MAX_VALID;
}

/**
 * Extremo (mínima/máxima) de um ponto resumido pelo servidor. Resumos gravados antes da TelemetryRollup
 * 5.1.0 podem ter o 149,8 °C dentro; até o reprocessamento, o ponto mostra só a média.
 */
export function isAggExtremePlausible(field: string, value: number): boolean {
  if (!Number.isFinite(value)) return false;
  if (field === 'air_temp') return isAirTempPlausible(value);
  if (field === 'air_humidity') return isAirHumidityPlausible(value);
  return true;
}
