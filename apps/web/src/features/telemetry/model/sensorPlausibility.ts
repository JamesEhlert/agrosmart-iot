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
