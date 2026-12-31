/**
 * =====================================================================================
 * ARQUIVO: src/features/telemetry/model/telemetry.schema.ts
 * PROJETO: AgroSmart Precision System (AgroSmart Precision IoT V5 — Web)
 * AUTOR: James Rafael Ehlert Reinard
 * DATA DE ATUALIZAÇÃO: 2026-12-07T21:30:00Z (UTC)
 * VERSÃO: v5.91.0 (WEB-BAT-01, WEB-WDX-01: tomada, bateria e supervisor); v5.87.0 (WEB-NULL-ZERO-01: valor ausente fica null; solo fora de 0 a 100 % fica sem valor); v5.62.0
 * PROPÓSITO: Desserialização defensiva e geração automática de alertas de integridade
 *            física dos periféricos do ESP32 (SPI MicroSD, I2C RTC, I2C AHT e ADC Solo).
 * CHANGELOG:
 * - v5.91.0: (WEB-BAT-01, WEB-WDX-01) `parseStationPower` (firmware 5.36.0+) e `parseStationSupervisor`
 *            (5.35.0+). Firmware sem os campos = null, e a tela fica como era.
 * - v5.87.0: (WEB-NULL-ZERO-01, auditoria do front de 21/12) campo de sensor ausente ou `null` vira `null`
 *            (antes virava 0 e a tela mostrava "0 %" com "Tudo certo"); `soil_moisture` fora de 0..100 %
 *            vira "sem leitura" com aviso (antes era cortado para 0 ou 100); chuva sem `rain_raw` nem
 *            `rain_pct` fica sem valor (antes "0 %, sem chuva").
 * - v5.86.1: (DATA-QUAL-01) leitura do ar fisicamente impossível (0,0 °C com 0 %, 149,8 °C, −29,6 °C) conta
 *            como falha do AHT (`ahtOk=false`, fica fora dos gráficos e das médias, aviso próprio); solo com
 *            `soil_raw` no teto/chão do ADC fica fora (`soilFault`). Regras em `sensorPlausibility.ts`.
 * - v5.67.0: (SENS-01/02) lê `sensors.pressure_hpa` (300..1100 hPa) e `sys.bmp_err`; avisos próprios
 *            para barômetro sem leitura, umidade parada (`aht_hum_frozen`) e AHT x BMP discordando
 *            (`aht_drift`), todos do firmware 5.31.0+.
 * - v5.64.0: lê `sys.ack_outbox_free` (firmware 5.30.3+).
 * - v5.62.0: (SD-3a, WEB-51) `parseStationStorage` e `parseStationRecovery`; alertas próprios para modo
 *            seguro, sensor do ar travado e perda na fila do cartão. Contador ausente = 0
 *            (telemetria schema 3, firmware 5.30.1+).
 * - v5.25.0: [Auditoria 02 + Roadmap 4.5]
 *            1. Filtra registros inválidos (arrays ou itens sem timestamp válido) para
 *               nunca fabricar leituras falsas com relógio do navegador;
 *            2. `parseFiniteNumber` impede que strings vazias ou `NaN` poluam as séries;
 *            3. Adiciona mensagem explicativa quando `sys.health === 'alert'` isolado;
 *            4. Mapeia campos opcionais `battery_v` e `battery_pct`.
 * =====================================================================================
 */

import { describeSoilFault, parseSoilFaultKind, soilFaultKind } from './soilReading';
import { CRASH_SLOW_ALERT_LEVEL, describeCrashSlow } from './stationStorage';
import { describePower, parseSupervisorState } from './stationPower';
import {
  isAirHumidityPlausible,
  isAirTempPlausible,
  isSoilRawPlausible,
  PERCENT_SENSOR_SLACK,
  RAIN_RAW_MAX_ADC,
  UV_INDEX_MAX,
  UV_INDEX_SLACK,
  withinRangeOrNull,
} from './sensorPlausibility';
import {
  StationLocalControls,
  StationPower,
  StationProtections,
  StationRecovery,
  StationStorage,
  StationSupervisor,
  TelemetryAgg,
  TelemetryAggMeta,
  TelemetryHistoryResponse,
  TelemetryModel,
} from './telemetry.types';

function parseBoolWithDefault(val: unknown, defaultValue: boolean): boolean {
  if (val === undefined || val === null) return defaultValue;
  if (typeof val === 'boolean') return val;
  if (typeof val === 'number') return val !== 0;
  if (typeof val === 'string') {
    const clean = val.trim().toLowerCase();
    if (clean === 'true' || clean === '1') return true;
    if (clean === 'false' || clean === '0') return false;
  }
  return defaultValue;
}

function parseOptionalInt(val: unknown): number | null {
  if (val === undefined || val === null || typeof val === 'boolean') return null;
  if (typeof val === 'string' && !val.trim()) return null;
  const n = Number(val);
  return Number.isFinite(n) ? Math.trunc(n) : null;
}

function parseOptionalFloat(val: unknown): number | null {
  if (val === undefined || val === null || typeof val === 'boolean') return null;
  if (typeof val === 'string' && !val.trim()) return null;
  const n = Number(val);
  return Number.isFinite(n) ? n : null;
}

/** web 5.87.0 (WEB-NULL-ZERO-01): ausente continua ausente; presente é limitado à faixa do mostrador. */
function clampOrNull(val: number | null, min: number, max: number): number | null {
  return val === null ? null : Math.max(min, Math.min(max, val));
}

/** web 5.87.0: faixa aceita para a umidade do solo em % (o firmware calcula 0..100). */
export const SOIL_PCT_MIN = 0;
export const SOIL_PCT_MAX = 100;

/** v5.67.0: faixa física aceita para a pressão (igual ao firmware: 300 a 1100 hPa). */
export const PRESSURE_MIN_HPA = 300;
export const PRESSURE_MAX_HPA = 1100;

function isPlainRecord(val: unknown): val is Record<string, unknown> {
  return typeof val === 'object' && val !== null && !Array.isArray(val);
}

/** v5.86.0 (DATA-01): só números finitos com nome de campo simples entram (nada de objeto aninhado). */
function parseAggNumbers(val: unknown): Record<string, number> {
  const out: Record<string, number> = {};
  if (!isPlainRecord(val)) return out;
  for (const [key, value] of Object.entries(val)) {
    if (!/^[a-z_0-9]{1,40}$/.test(key)) continue;
    const n = parseOptionalFloat(value);
    if (n !== null) out[key] = n;
  }
  return out;
}

/** v5.86.0 (DATA-01): bloco `agg` de um ponto resumido; ausente ou malformado = leitura comum (null). */
export function parseTelemetryAgg(val: unknown): TelemetryAgg | null {
  if (!isPlainRecord(val)) return null;
  const n = parseOptionalInt(val.n);
  if (n === null || n <= 0) return null;
  return { n, min: parseAggNumbers(val.min), max: parseAggNumbers(val.max) };
}

/** v5.86.0 (DATA-01): bloco `agg` da resposta (como o servidor montou os pontos). */
export function parseTelemetryAggMeta(val: unknown): TelemetryAggMeta | null {
  if (!isPlainRecord(val)) return null;
  if (val.mode !== 'rollup' && val.mode !== 'raw') return null;
  const bucket = parseOptionalInt(val.bucket_s);
  return { mode: val.mode, bucketS: bucket !== null && bucket > 0 ? bucket : 0 };
}

/**
 * Converte um item JSON vindo do DynamoDB em um objeto `TelemetryModel` validado.
 */
export function parseTelemetryItem(raw: Record<string, unknown>): TelemetryModel {
  const sensors = isPlainRecord(raw.sensors) ? raw.sensors : {};
  const sys = isPlainRecord(raw.sys) ? raw.sys : {};

  // web 5.87.0 (WEB-NULL-ZERO-01): sem `rain_raw` e sem `rain_pct` não há leitura de chuva (antes o
  // valor ausente virava 4095 = "0 %, sem chuva").
  // web 5.90.0 (WEB-SENSOR-RANGE-01): leitura fora do que o ADC e o firmware conseguem produzir é lixo
  // e fica sem valor (antes −1E+120 virava "100 %, chuva detectada").
  const rainRaw = withinRangeOrNull(parseOptionalInt(sensors.rain_raw), 0, RAIN_RAW_MAX_ADC);
  const computedRainPct =
    rainRaw === null
      ? null
      : Math.max(0, Math.min(100, Math.trunc(((4095 - rainRaw) * 100) / (4095 - 1500))));
  const explicitRainPctRaw = parseOptionalFloat(sensors.rain_pct);
  const explicitRainPct = withinRangeOrNull(explicitRainPctRaw, 0, 100, PERCENT_SENSOR_SLACK);
  // `rain_pct` presente mas impossível não cai no cálculo pelo `rain_raw`: a leitura inteira é suspeita
  const rainPct =
    explicitRainPctRaw !== null
      ? explicitRainPct === null
        ? null
        : Math.round(explicitRainPct)
      : computedRainPct;

  const rainDetected =
    sensors.rain_detected !== undefined && sensors.rain_detected !== null
      ? parseBoolWithDefault(sensors.rain_detected, false)
      : rainPct !== null && rainPct > 50;

  // v5.86.1 (DATA-QUAL-01): ADC do solo no teto/chão sem `soil_fault` (firmware antigo) também é falha.
  const soilRawForFault = parseOptionalFloat(sensors.soil_raw);
  const soilFault =
    parseBoolWithDefault(sensors.soil_fault, false) ||
    parseBoolWithDefault(sys.soil_fault, false) ||
    !isSoilRawPlausible(soilRawForFault);

  // web 5.87.0 (WEB-NULL-ZERO-01): umidade do solo fora de 0..100 % é leitura impossível: fica sem valor
  // e com aviso. Não vira `soilFault` (essa marca é da estação e o texto dela fala das regas puladas).
  const soilPctRaw = parseOptionalFloat(sensors.soil_moisture);
  const soilOutOfRange = soilPctRaw !== null && (soilPctRaw < SOIL_PCT_MIN || soilPctRaw > SOIL_PCT_MAX);
  const soilMoisture = soilOutOfRange ? null : soilPctRaw;

  const sdOk = parseBoolWithDefault(sys.sd_ok, true);
  const rtcOk = parseBoolWithDefault(sys.rtc_ok, true);
  // v5.86.1 (DATA-QUAL-01): o firmware até a 5.35.2 manda 0,0 °C e 0 % com `aht_ok=true` quando a leitura
  // falha e o sensor reinicia na hora (FW-AHT-ZERO-01). Leitura impossível = falha do AHT nesta leitura.
  // Campo ausente não conta (pacote sem sensor de ar, ou ponto resumido só com um dos dois).
  const ahtReported = parseBoolWithDefault(sys.aht_ok, true);
  const airTempRaw = parseOptionalFloat(sensors.air_temp);
  const airHumRaw = parseOptionalFloat(sensors.air_humidity);
  const airImplausible =
    ahtReported &&
    ((airTempRaw !== null && !isAirTempPlausible(airTempRaw)) ||
      (airHumRaw !== null && !isAirHumidityPlausible(airHumRaw)));
  const ahtOk = ahtReported && !airImplausible;
  const sdErrors = parseOptionalInt(sys.sd_err) ?? 0;
  const corruptLines = parseOptionalInt(sys.corrupt_lines) ?? 0;
  const rainInterlocks = parseOptionalInt(sys.rain_interlocks) ?? 0;
  const healthStatus = typeof sys.health === 'string' ? sys.health : null;
  // v5.67.0 (SENS-01): pressão só quando plausível (mesma faixa que o firmware aceita).
  const pressureRaw = parseOptionalFloat(sensors.pressure_hpa);
  const pressureHpa =
    pressureRaw !== null && pressureRaw >= PRESSURE_MIN_HPA && pressureRaw <= PRESSURE_MAX_HPA
      ? Math.round(pressureRaw * 100) / 100
      : null;
  const bmpErrors = Math.max(0, parseOptionalInt(sys.bmp_err) ?? 0);

  // web 5.81.2 (WEB-SURVIVAL-01): no modo seguro por travamentos a fw 5.33.0+ NÃO monta o cartão de
  // propósito (FW-SURVIVAL-01). "Falha de SPI" assustava à toa no TB-33 de 12/12.
  const safeRaw = typeof sys.safe === 'string' ? sys.safe.trim().toLowerCase() : '';
  const sdPausedBySafeMode = !sdOk && safeRaw.includes('crash');
  const hardwareAlerts: string[] = [];
  if (!sdOk) {
    hardwareAlerts.push(
      sdPausedBySafeMode
        ? 'Cartão pausado de propósito pelo modo seguro: as leituras vão direto para a nuvem até ele acabar (até 30 min).'
        : 'Cartão MicroSD indisponível ou com falha de comunicação SPI.',
    );
  }
  if (!rtcOk) {
    hardwareAlerts.push('Módulo RTC DS3231 (Relógio I2C) não detectado.');
  }
  if (airImplausible) {
    hardwareAlerts.push(
      'Sensor de Temp./Umidade do Ar mandou uma leitura impossível: ela fica fora dos gráficos e das médias.',
    );
  } else if (!ahtOk) {
    hardwareAlerts.push('Sensor de Temp./Umidade do Ar (AHT I2C) com falha de leitura.');
  }
  // v5.69.0 (WEB-SOIL-01): "fora do solo" (leitura alta) e "sem sinal" (leitura baixa) têm textos próprios.
  const soilRawParsed = parseOptionalInt(sensors.soil_raw);
  const soilFaultKindReported = parseSoilFaultKind(sensors.soil_fault_kind);
  const soilKind = soilFaultKind({
    soilFault,
    soilRaw: soilRawParsed,
    soilFaultKind: soilFaultKindReported,
  });
  if (soilKind) {
    hardwareAlerts.push(describeSoilFault(soilKind, soilRawParsed).alert);
  }
  if (soilOutOfRange && !soilKind) {
    hardwareAlerts.push(
      'Sensor de Umidade do Solo mandou um valor impossível (fora de 0 a 100 %): a leitura fica sem valor.',
    );
  }
  if (corruptLines > 0) {
    hardwareAlerts.push(
      `${corruptLines} registro(s) corrompido(s) no SD foram isolados e descartados.`,
    );
  }

  // v5.62.0 (WEB-51): modo seguro e sensor travado com mensagem própria (antes: alerta genérico).
  const recovery = parseStationRecovery(sys);
  if (recovery.safeMode) {
    hardwareAlerts.push(describeSafeMode(recovery.safeMode));
  }
  if (recovery.crashSlow >= CRASH_SLOW_ALERT_LEVEL) {
    hardwareAlerts.push(describeCrashSlow(recovery.crashSlow));
  }
  if (recovery.ahtFrozen) {
    hardwareAlerts.push(
      'Sensor do ar com temperatura e umidade idênticas há 6 h: possivelmente travado (as leituras continuam sendo enviadas).',
    );
  }
  // v5.67.0 (SENS-01/02): avisos do sensor de ar novo (AHT20 + BMP280, firmware 5.31.0+).
  if (pressureHpa === null && bmpErrors > 0) {
    hardwareAlerts.push(
      'Barômetro (BMP280) sem leitura válida agora: confira os fios da plaquinha do sensor de ar (I2C).',
    );
  }
  if (parseBoolWithDefault(sys.aht_hum_frozen, false)) {
    hardwareAlerts.push(
      'Umidade do ar parada há horas enquanto a temperatura varia: o sensor de umidade pode estar travado.',
    );
  }
  if (parseBoolWithDefault(sys.aht_drift, false)) {
    hardwareAlerts.push(
      'As temperaturas do AHT20 e do BMP280 discordam há mais de 30 min: um dos sensores pode estar com defeito ou aquecido.',
    );
  }
  // v5.91.0 (WEB-BAT-01): só o defeito do sensor é "hardware"; "na bateria" é estado e tem aviso próprio.
  const power = parseStationPower(sys);
  const powerFault = power?.senseFault ? (describePower(power)?.alert ?? null) : null;
  if (powerFault) hardwareAlerts.push(powerFault);
  const storage = parseStationStorage(sys);
  if (storage && storage.lost > 0) {
    hardwareAlerts.push(
      `${storage.lost} trecho(s) da fila do cartão perdidos sem cópia na memória desde o boot.`,
    );
  }

  const hasHardwareFault =
    !sdOk || !rtcOk || !ahtOk || soilFault || soilOutOfRange || healthStatus === 'alert';

  if (hasHardwareFault && hardwareAlerts.length === 0) {
    hardwareAlerts.push(
      'A estação reportou estado de alerta geral no autodiagnóstico embarcado.',
    );
  }

  const rawTs = parseOptionalFloat(raw.timestamp) ?? 0;
  const timestamp =
    rawTs > 0
      ? new Date(rawTs > 100_000_000_000 ? rawTs : rawTs * 1000)
      : new Date(0);

  return {
    airTemp: airTempRaw,
    airHumidity: clampOrNull(airHumRaw, 0, 100),
    soilMoisture,
    soilOutOfRange,
    soilRaw: soilRawParsed,
    soilFaultKind: soilFaultKindReported,
    soilMv: parseOptionalInt(sensors.soil_mv),
    uvIndex: withinRangeOrNull(parseOptionalFloat(sensors.uv_index), 0, UV_INDEX_MAX, UV_INDEX_SLACK),
    lightLevel: withinRangeOrNull(parseOptionalFloat(sensors.light_level), 0, 100, PERCENT_SENSOR_SLACK),
    rainRaw,
    rainPct,
    rainDetected,
    pressureHpa,
    bmpErrors,
    timestamp,
    agg: parseTelemetryAgg(raw.agg),
    fw: typeof sys.fw === 'string' && sys.fw.trim() ? sys.fw.trim().replace(/^[vV]/, '') : null,
    part: typeof sys.part === 'string' && sys.part.trim() ? sys.part.trim() : null,
    rssi: parseOptionalInt(sys.rssi),
    uptimeSeconds: parseOptionalInt(sys.uptime_s),
    freeHeap: parseOptionalInt(sys.heap),
    bootCount: parseOptionalInt(sys.boot_count),
    bootId: typeof sys.boot_id === 'string' ? sys.boot_id : null,
    sessionSeq: parseOptionalInt(sys.session_seq),
    resetReason: typeof sys.reset_reason === 'string' ? sys.reset_reason : null,
    tsSource: typeof sys.ts_source === 'string' ? sys.ts_source : null,
    pendingBytes: parseOptionalInt(sys.pending_bytes),
    wifiDisconnects: parseOptionalInt(sys.wifi_disc),
    mqttReconnects: parseOptionalInt(sys.mqtt_reconn),
    teleIntMs: parseOptionalInt(sys.tele_int_ms),
    soilDry: parseOptionalInt(sys.soil_dry),
    soilWet: parseOptionalInt(sys.soil_wet),
    batteryVoltage: parseOptionalFloat(sys.battery_v ?? sensors.battery_v),
    batteryPct: parseOptionalInt(sys.battery_pct ?? sensors.battery_pct),
    healthStatus,
    sdOk,
    sdPausedBySafeMode,
    rtcOk,
    ahtOk,
    soilFault,
    sdErrors,
    corruptLines,
    rainInterlocks,
    hasHardwareFault,
    hardwareAlerts,
    protections: parseStationProtections(sys),
    localControls: parseStationLocalControls(sys),
    storage,
    recovery,
    power,
    supervisor: parseStationSupervisor(sys),
  };
}

/** v5.91.0: tensões que os divisores da estação conseguem medir; fora disso é lixo. */
const MAINS_V_MAX = 7;
const BATTERY_V_MAX = 5;

/**
 * v5.91.0 (WEB-BAT-01): energia (firmware 5.36.0+). `pwr_armed` vai em toda leitura dessa versão; sem
 * ele não há bloco (firmware antigo, ou convidado antes da GetTelemetry que entrega os campos).
 */
export function parseStationPower(sys: Record<string, unknown>): StationPower | null {
  if (sys.pwr_armed === undefined || sys.pwr_armed === null) return null;
  const armed = parseBoolWithDefault(sys.pwr_armed, false);
  const src = typeof sys.pwr_src === 'string' ? sys.pwr_src.trim().toLowerCase() : '';
  const batteryV = withinRangeOrNull(parseOptionalFloat(sys.battery_v), 0, BATTERY_V_MAX);
  return {
    armed,
    source: armed && (src === 'mains' || src === 'battery') ? src : null,
    senseFault: armed && parseBoolWithDefault(sys.pwr_sense_fault, false),
    mainsV: withinRangeOrNull(parseOptionalFloat(sys.mains_v), 0, MAINS_V_MAX),
    batteryV,
    batteryPct: batteryV === null ? null : withinRangeOrNull(parseOptionalInt(sys.battery_pct), 0, 100),
    batteryLow: parseBoolWithDefault(sys.battery_low, false),
  };
}

/** v5.91.0 (WEB-WDX-01): supervisor externo (firmware 5.35.0+). "off" = recurso desligado = null. */
export function parseStationSupervisor(sys: Record<string, unknown>): StationSupervisor | null {
  const state = parseSupervisorState(sys.wdx);
  return state ? { state, resets: Math.max(0, parseOptionalInt(sys.wdx_n) ?? 0) } : null;
}

/** v5.62.0 (WEB-51): texto do modo seguro (firmware 5.29.1+). */
export function describeSafeMode(mode: 'power' | 'crash' | 'power+crash'): string {
  if (mode === 'power') {
    return 'Modo seguro por energia instável: ligar a válvula está bloqueado até a energia estabilizar.';
  }
  if (mode === 'crash') {
    return 'Modo seguro por reinícios anormais em série: ligar a válvula fica bloqueado por até 30 min.';
  }
  return 'Modo seguro por energia instável e reinícios anormais: ligar a válvula está bloqueado.';
}

/** v5.62.0 (WEB-51): modo seguro e autorrecuperação (ausente = 0 / desligado). */
export function parseStationRecovery(sys: Record<string, unknown>): StationRecovery {
  const safe = typeof sys.safe === 'string' ? sys.safe.trim().toLowerCase() : '';
  const safeMode = safe === 'power' || safe === 'crash' || safe === 'power+crash' ? safe : null;
  const nonNeg = (v: unknown) => Math.max(0, parseOptionalInt(v) ?? 0);
  return {
    safeMode,
    crashStreak: nonNeg(sys.crash_streak),
    i2cErrors: nonNeg(sys.i2c_err),
    i2cRecoveries: nonNeg(sys.i2c_rec),
    ahtFrozen: parseBoolWithDefault(sys.aht_frozen, false),
    telemetryTrimmed: nonNeg(sys.tel_trim),
    crashSlow: nonNeg(sys.crash_slow),
  };
}

/**
 * v5.62.0 (SD-3a): cartão de memória (firmware 5.30.0+); versões antigas devolvem null.
 * Contadores de erro ausentes valem 0 (schema 3, firmware 5.30.1+).
 */
export function parseStationStorage(sys: Record<string, unknown>): StationStorage | null {
  const hasAny = ['sd_used_pct', 'sd_free_mb', 'hist_days', 'hist_del'].some(
    (k) => sys[k] !== undefined && sys[k] !== null,
  );
  if (!hasAny) return null;
  const nonNeg = (v: unknown) => Math.max(0, parseOptionalInt(v) ?? 0);
  const optNonNeg = (v: unknown) => {
    const n = parseOptionalInt(v);
    return n === null || n < 0 ? null : n;
  };
  const used = optNonNeg(sys.sd_used_pct);
  return {
    freeMb: optNonNeg(sys.sd_free_mb),
    usedPct: used === null ? null : Math.min(100, used),
    histDays: optNonNeg(sys.hist_days),
    histDeleted: nonNeg(sys.hist_del),
    pendingBytes: optNonNeg(sys.pending_bytes),
    unconfirmedLines: optNonNeg(sys.tel_unconf),
    verifyFails: nonNeg(sys.sd_vfail),
    repairs: nonNeg(sys.sd_repair),
    lost: nonNeg(sys.sd_lost),
    writeErrors: nonNeg(sys.sd_err),
    queueFull: nonNeg(sys.q_full),
    // v5.69.0: só entra quando a estação manda (firmware 5.32.2+ e sd_err > 0)
    ...(optNonNeg(sys.sd_err_ago) !== null ? { writeErrorAgoS: optNonNeg(sys.sd_err_ago) } : {}),
  };
}

/** v5.41.0: display e botões (firmware 5.27.0+); versões antigas devolvem null. */
export function parseStationLocalControls(sys: Record<string, unknown>): StationLocalControls | null {
  if (sys.disp === undefined || sys.disp === null) return null;
  const left = parseOptionalInt(sys.disp_left_s);
  const btn = parseOptionalInt(sys.btn_min);
  const fault = parseOptionalInt(sys.btn_fault);
  // v5.65.0 (FW-BTN-2): contadores da proteção do botão do display (schema 3: ausente = 0).
  const nonNeg = (v: unknown) => Math.max(0, parseOptionalInt(v) ?? 0);
  return {
    displayOn: parseBoolWithDefault(sys.disp, false),
    displayDefaultOn: parseBoolWithDefault(sys.disp_def, true),
    displayLeftS: left !== null && left > 0 ? left : 0,
    btnIrrigMin: btn !== null && btn >= 1 && btn <= 15 ? btn : null,
    btnFault: fault !== null && fault > 0 ? fault & 3 : 0,
    displayTapIgnored: nonNeg(sys.disp_tap_ign),
    displayPauses: nonNeg(sys.disp_pause),
  };
}

/** AGRO_E1: lê as proteções do firmware 5.26.0+; versões antigas devolvem null. */
export function parseStationProtections(sys: Record<string, unknown>): StationProtections | null {
  const hasAny = ['flood_rejects', 'ack_outbox_used', 'ack_write_fail', 'ack_abandoned'].some(
    (k) => sys[k] !== undefined && sys[k] !== null,
  );
  if (!hasAny) return null;
  return {
    ackOutboxUsed: parseOptionalInt(sys.ack_outbox_used),
    ackOutboxFree: parseOptionalInt(sys.ack_outbox_free),
    ackOutboxPending: parseOptionalInt(sys.ack_outbox_pending),
    ackOutboxFault: parseBoolWithDefault(sys.ack_outbox_fault, false),
    floodRejects: parseOptionalInt(sys.flood_rejects) ?? 0,
    cmdRejected: parseOptionalInt(sys.cmd_rejected) ?? 0,
    ackWriteFail: parseOptionalInt(sys.ack_write_fail) ?? 0,
    ackAbandoned: parseOptionalInt(sys.ack_abandoned) ?? 0,
    ackRepaired: parseOptionalInt(sys.ack_repaired) ?? 0,
    nvsFree: parseOptionalInt(sys.nvs_free),
  };
}

/**
 * Desserializa a resposta completa da Lambda `AgroSmart_V5_GetTelemetry`,
 * descartando entradas malformadas ou sem timestamp válido.
 */
export function parseTelemetryHistoryResponse(
  root: Record<string, unknown>,
): TelemetryHistoryResponse {
  const rawList = Array.isArray(root?.data) ? root.data : [];
  const items = rawList
    .filter((item): item is Record<string, unknown> => {
      if (!isPlainRecord(item)) return false;
      const ts = parseOptionalFloat(item.timestamp);
      return ts !== null && ts > 0;
    })
    .map(parseTelemetryItem);

  return {
    items,
    count: parseOptionalInt(root?.count) ?? items.length,
    rawScannedCount: parseOptionalInt(root?.raw_scanned_count) ?? items.length,
    downsampled: Boolean(root?.downsampled),
    truncatedBy1Mb: Boolean(root?.truncated_by_1mb),
    partialWindow: Boolean(root?.partial_window),
    coveredStartTs: parseOptionalInt(root?.covered_start_ts),
    coveredEndTs: parseOptionalInt(root?.covered_end_ts),
    nextToken:
      typeof root?.next_token === 'string' && root.next_token.trim()
        ? root.next_token.trim()
        : null,
    agg: parseTelemetryAggMeta(root?.agg),
  };
}