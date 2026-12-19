/**
 * =====================================================================================
 * ARQUIVO: src/features/telemetry/api/telemetryApi.ts
 * PROJETO: AgroSmart Precision System (AgroSmart Precision IoT V5 — Web)
 * AUTOR: James Rafael Ehlert Reinard
 * DATA DE ATUALIZAÇÃO: 2026-11-05T03:00:00-03:00
 * VERSÃO: v5.25.2-diag
 * PROPÓSITO: Cliente REST para consulta de séries temporais no Amazon DynamoDB via
 *            endpoint `GET /telemetry` com log de auditoria das amostras recebidas.
 * =====================================================================================
 */

import { awsAuthenticatedFetch } from '../../../shared/api/httpClient';
import { EnvConfig } from '../../../shared/config/env';
import { logWebDiagnostic } from '../../../shared/lib/diagnostics';
import { parseTelemetryHistoryResponse } from '../model/telemetry.schema';
import { TelemetryHistoryResponse, TelemetryModel } from '../model/telemetry.types';

export async function fetchLatestTelemetry(
  deviceId: string,
  signal?: AbortSignal,
): Promise<TelemetryModel | null> {
  const params = new URLSearchParams({
    device_id: deviceId,
    limit: '1',
  });
  const url = `${EnvConfig.aws.telemetryEndpoint}?${params.toString()}`;
  const raw = await awsAuthenticatedFetch<Record<string, unknown>>(url, {
    method: 'GET',
    signal,
  });

  const rawItems = Array.isArray(raw.data) ? (raw.data as Record<string, unknown>[]) : [];
  const firstRaw = rawItems.length > 0 ? rawItems[0] : null;
  const parsed = parseTelemetryHistoryResponse(raw);
  const latest = parsed.items.length > 0 ? parsed.items[0] : null;

  if (latest && firstRaw) {
    const rawSensors = (firstRaw.sensors as Record<string, unknown> | undefined) ?? {};
    const rawSys = (firstRaw.sys as Record<string, unknown> | undefined) ?? {};
    logWebDiagnostic('INFO', 'telemetry.latest.received', {
      device_id: deviceId,
      telemetry_id: firstRaw.telemetry_id ?? null,
      telemetry_seq: firstRaw.telemetry_seq ?? null,
      device_ts: firstRaw.timestamp ?? null,
      soil_moisture_pct: latest.soilMoisture,
      soil_raw_adc: rawSensors.soil_raw ?? latest.soilRaw,
      soil_fault: latest.soilFault,
      // v5.69.0 (WEB-SOIL-01): tipo da falha, tensão e calibração ativa na placa, para cruzar com a serial
      soil_fault_kind: rawSensors.soil_fault_kind ?? null,
      soil_mv: rawSensors.soil_mv ?? null,
      soil_dry: rawSys.soil_dry ?? null,
      soil_wet: rawSys.soil_wet ?? null,
      rain_detected: latest.rainDetected,
      rain_raw_adc: rawSensors.rain_raw ?? latest.rainRaw,
      air_temp_c: latest.airTemp,
      air_humidity_pct: latest.airHumidity,
      light_level_pct: latest.lightLevel,
      uv_index: latest.uvIndex,
      fw: latest.fw,
      boot_id: rawSys.boot_id ?? null,
      session_seq: rawSys.session_seq ?? null,
      pending_bytes: latest.pendingBytes,
      // Não existe `valveState` no TelemetryModel: usa apenas campos brutos,
      // caso estejam presentes na amostra, sem inventar valor de estado.
      valve_state: firstRaw.valve_state ?? rawSys.valve_state ?? null,
    });
  }

  return latest;
}

/** v5.56.2: leitura mínima da válvula (para confirmar um comando pela API da AWS). */
export interface ValveReading {
  valveState: number | null;
  seq: number | null;
  deviceTs: number | null;
}

/** Extrai a válvula da resposta bruta do GET /telemetry (campo em `sys` ou na raiz). */
export function parseValveReading(raw: Record<string, unknown>): ValveReading | null {
  const items = Array.isArray(raw.data) ? (raw.data as Record<string, unknown>[]) : [];
  const first = items[0];
  if (!first) return null;
  const sys = (first.sys as Record<string, unknown> | undefined) ?? {};
  const num = (v: unknown): number | null => {
    const n = typeof v === 'number' ? v : typeof v === 'string' && v.trim() !== '' ? Number(v) : NaN;
    return Number.isFinite(n) ? n : null;
  };
  return {
    valveState: num(sys.valve_state ?? first.valve_state),
    seq: num(first.telemetry_seq),
    deviceTs: num(first.timestamp),
  };
}

/**
 * v5.56.2: última leitura da válvula pela API da AWS — a mesma porta que já envia os
 * comandos. A estação publica uma leitura no instante em que a válvula muda (não espera o
 * ciclo de 30 s), então isso confirma o comando mesmo se o tempo real do Firestore falhar.
 */
export async function fetchLatestValveReading(deviceId: string, signal?: AbortSignal): Promise<ValveReading | null> {
  const params = new URLSearchParams({ device_id: deviceId, limit: '1' });
  const raw = await awsAuthenticatedFetch<Record<string, unknown>>(`${EnvConfig.aws.telemetryEndpoint}?${params.toString()}`, { method: 'GET', signal });
  return parseValveReading(raw);
}

export interface FetchTelemetryHistoryParams {
  deviceId: string;
  limit?: number;
  nextToken?: string | null;
  startDate?: Date;
  endDate?: Date;
  downsample?: number;
  /**
   * v5.86.0 (DATA-01): pede pontos resumidos (`agg=auto`, GetTelemetry 5.31.0+): média, mínima e máxima
   * por intervalo, lidos dos resumos de 15 min em períodos longos. Uma Lambda antiga ignora o parâmetro e
   * responde como antes (`downsample`), então o site funciona com as duas.
   */
  agg?: boolean;
  /** Fuso da estação em minutos (múltiplo de 15), para alinhar os intervalos ao relógio local. */
  tzMinutes?: number | null;
  signal?: AbortSignal;
}

export async function fetchTelemetryHistory(
  params: FetchTelemetryHistoryParams,
): Promise<TelemetryHistoryResponse> {
  const query = new URLSearchParams({
    device_id: params.deviceId,
    limit: String(params.limit ?? 50),
  });

  if (params.nextToken) {
    query.set('next_token', params.nextToken);
  }
  if (params.startDate && params.endDate) {
    query.set('start_time', String(Math.floor(params.startDate.getTime() / 1000)));
    query.set('end_time', String(Math.floor(params.endDate.getTime() / 1000)));
  }
  if (params.downsample && params.downsample > 0) {
    query.set('downsample', String(params.downsample));
  }
  if (params.agg && params.startDate && params.endDate) {
    query.set('agg', 'auto');
    if (typeof params.tzMinutes === 'number' && Number.isInteger(params.tzMinutes) && params.tzMinutes !== 0) {
      query.set('tz', String(params.tzMinutes));
    }
  }

  const url = `${EnvConfig.aws.telemetryEndpoint}?${query.toString()}`;
  const raw = await awsAuthenticatedFetch<Record<string, unknown>>(url, {
    method: 'GET',
    signal: params.signal,
  });

  const parsed = parseTelemetryHistoryResponse(raw);
  logWebDiagnostic('DEBUG', 'telemetry.history.received', {
    device_id: params.deviceId,
    returned_count: parsed.items.length,
    raw_scanned_count: parsed.rawScannedCount,
    downsampled: parsed.downsampled,
    partial_window: parsed.partialWindow,
    has_next_token: Boolean(parsed.nextToken),
    // v5.86.0 (DATA-01): de onde vieram os pontos (resumos de 15 min, leitura bruta ou caminho antigo)
    agg_requested: Boolean(params.agg),
    agg_mode: parsed.agg?.mode ?? null,
    agg_bucket_s: parsed.agg?.bucketS ?? null,
  });

  return parsed;
}
