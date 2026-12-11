/**
 * =====================================================================================
 * ARQUIVO: src/features/telemetry/model/soilReading.ts
 * PROJETO: AgroSmart Precision IoT V5 — Web
 * VERSÃO: v5.71.0 (WEB-CAL-02: valores iniciais do formulário vêm da placa); v5.69.0 (WEB-SOIL-01, WEB-CAL-01)
 * PROPÓSITO: Regras puras (sem React) para explicar a falha do sensor de solo e ajudar na
 *            calibração. Espelha `firmware/include/core/soil_reading.h`.
 *
 *   O que se viu em 10/12/2026 (18:07–19:06Z, sensor fora da terra): no ar a leitura bruta
 *   encostava no teto do ADC (4095) e o card dizia "CABO/ADC"; na mão caía para 1303–2911.
 *   "Leitura alta" (sensor fora do solo, seco além da escala) e "leitura baixa" (cabo solto,
 *   sem alimentação) pedem ações diferentes e tinham o mesmo nome.
 *
 *   Funciona com qualquer firmware: usa `sensors.soil_fault_kind` quando existe (fw com
 *   SOIL-DIAG-01) e, sem ele, deduz o tipo pela leitura bruta.
 * =====================================================================================
 */

/** Mesmos limites do firmware (`SOIL_RAW_MIN_VALID` / `SOIL_RAW_MAX_VALID`) e da SendCommand. */
export const SOIL_RAW_MIN_VALID = 100;
export const SOIL_RAW_MAX_VALID = 4080;
/** Margem mínima entre seco e molhado (`SOIL_CALIB_MIN_DELTA`). */
export const SOIL_CALIB_MIN_DELTA = 100;
/** A partir daqui a leitura está a menos de ~180 contagens do teto: avisar antes de virar falha. */
export const SOIL_RAW_NEAR_MAX = 3900;

export type SoilFaultKind = 'high' | 'low' | 'unknown';

export interface SoilFaultInput {
  soilFault: boolean;
  soilRaw: number | null;
  /** Tipo informado pela estação (`sensors.soil_fault_kind`), quando o firmware envia. */
  soilFaultKind?: string | null;
}

/** Normaliza o texto vindo da estação; qualquer outro valor é ignorado. */
export function parseSoilFaultKind(value: unknown): 'high' | 'low' | null {
  if (typeof value !== 'string') return null;
  const v = value.trim().toLowerCase();
  return v === 'high' || v === 'low' ? v : null;
}

/** Tipo da falha, ou null quando a leitura está boa. */
export function soilFaultKind(input: SoilFaultInput): SoilFaultKind | null {
  if (!input.soilFault) return null;
  const reported = parseSoilFaultKind(input.soilFaultKind);
  if (reported) return reported;
  if (input.soilRaw === null || !Number.isFinite(input.soilRaw)) return 'unknown';
  if (input.soilRaw > SOIL_RAW_MAX_VALID) return 'high';
  if (input.soilRaw < SOIL_RAW_MIN_VALID) return 'low';
  return 'unknown';
}

export interface SoilFaultText {
  /** Texto grande do card. */
  value: string;
  /** Linha de baixo do card. */
  subLabel: string;
  /** Frase completa para a lista de alertas de hardware. */
  alert: string;
}

function rawText(raw: number | null): string {
  return raw === null || !Number.isFinite(raw) ? 'sem leitura' : `leitura ${Math.trunc(raw)}`;
}

/** Texto do card e do alerta para cada tipo de falha. */
export function describeSoilFault(kind: SoilFaultKind, soilRaw: number | null): SoilFaultText {
  if (kind === 'high') {
    return {
      value: 'FORA DO SOLO',
      subLabel: `${capitalize(rawText(soilRaw))} acima de ${SOIL_RAW_MAX_VALID}: sensor fora da terra ou no limite do ADC`,
      alert: `Sensor de solo com leitura alta demais (${rawText(soilRaw)}, limite ${SOIL_RAW_MAX_VALID}): sensor fora da terra, solo seco além da escala ou saída acima do que a placa mede. As agendas ficam suspensas.`,
    };
  }
  if (kind === 'low') {
    return {
      value: 'SEM SINAL',
      subLabel: `${capitalize(rawText(soilRaw))} abaixo de ${SOIL_RAW_MIN_VALID}: cabo solto ou sensor sem alimentação`,
      alert: `Sensor de solo sem sinal (${rawText(soilRaw)}, mínimo ${SOIL_RAW_MIN_VALID}): verifique o cabo, a chave e a alimentação do sensor (GPIO 34). As agendas ficam suspensas.`,
    };
  }
  return {
    value: 'CABO/ADC',
    subLabel: `Leitura ADC fora da faixa (${SOIL_RAW_MIN_VALID}..${SOIL_RAW_MAX_VALID})`,
    alert: 'Sensor de Solo com leitura elétrica inválida (verifique cabo ou conexão no GPIO 34).',
  };
}

function capitalize(text: string): string {
  return text.charAt(0).toUpperCase() + text.slice(1);
}

/** A leitura bruta pode ser usada como ponto de calibração? (dentro da faixa e sem falha) */
export function isRawUsableForCalibration(soilRaw: number | null, soilFault: boolean): boolean {
  return (
    !soilFault &&
    soilRaw !== null &&
    Number.isFinite(soilRaw) &&
    soilRaw >= SOIL_RAW_MIN_VALID &&
    soilRaw <= SOIL_RAW_MAX_VALID
  );
}

/** Leitura boa, mas a menos de ~180 contagens do teto (pode virar falha com calor ou solo seco). */
export function isSoilNearMax(soilRaw: number | null, soilFault: boolean): boolean {
  return isRawUsableForCalibration(soilRaw, soilFault) && (soilRaw as number) >= SOIL_RAW_NEAR_MAX;
}

export interface CalibrationCompare {
  /** O que a placa informou no último pacote difere do que o site guarda? */
  differs: boolean;
  boardDry: number | null;
  boardWet: number | null;
}

/** Compara a calibração do Firestore com a que a placa reporta em `sys.soil_dry/soil_wet`. */
export function compareCalibration(
  savedDry: number,
  savedWet: number,
  boardDry: number | null,
  boardWet: number | null,
): CalibrationCompare {
  const known = boardDry !== null && boardWet !== null;
  return {
    differs: known && (boardDry !== savedDry || boardWet !== savedWet),
    boardDry,
    boardWet,
  };
}

/**
 * Erro de validação da calibração (mesmas regras do servidor e do firmware), ou null se válida.
 * Seco = leitura mais alta (0 %); molhado = leitura mais baixa (100 %).
 */
export function calibrationError(dry: number, wet: number): string | null {
  if (
    !Number.isFinite(dry) ||
    !Number.isFinite(wet) ||
    dry < SOIL_RAW_MIN_VALID ||
    dry > SOIL_RAW_MAX_VALID ||
    wet < SOIL_RAW_MIN_VALID ||
    wet > SOIL_RAW_MAX_VALID
  ) {
    return `Os valores ADC de calibração devem estar dentro da faixa física (${SOIL_RAW_MIN_VALID} a ${SOIL_RAW_MAX_VALID}).`;
  }
  if (dry - wet < SOIL_CALIB_MIN_DELTA) {
    return `Margem insuficiente: Solo Seco (${dry}) deve ser pelo menos ${SOIL_CALIB_MIN_DELTA} unidades maior que Solo Molhado (${wet}).`;
  }
  return null;
}

/**
 * A leitura é recente o bastante para servir de ponto de calibração?
 * Aceita até 3 intervalos de coleta (mínimo de 2 minutos); relógio da estação adiantado conta como recente.
 */
export function isReadingFresh(readingMs: number, nowMs: number, intervalMs: number): boolean {
  if (!Number.isFinite(readingMs) || readingMs <= 0) return false;
  const limitMs = Math.max(120_000, 3 * (Number.isFinite(intervalMs) && intervalMs > 0 ? intervalMs : 30_000));
  return nowMs - readingMs <= limitMs;
}

/** Padrões de fábrica do firmware (`SOIL_RAW_DRY_DEFAULT` / `SOIL_RAW_WET_DEFAULT`). */
export const SOIL_RAW_DRY_FACTORY = 3000;
export const SOIL_RAW_WET_FACTORY = 1200;
export const TELEMETRY_INTERVAL_DEFAULT_MS = 30_000;

export type CalibrationSource = 'board' | 'site' | 'factory';

export interface CalibrationBaselineInput {
  /** `sys.soil_dry` / `sys.soil_wet` / `sys.tele_int_ms` do último pacote (null = não informado). */
  boardDry: number | null;
  boardWet: number | null;
  boardIntervalMs: number | null;
  /** `settings.soil_raw_*` / `settings.telemetry_interval_ms` do Firestore (0 ou ausente = não guardado). */
  savedDry: number | null | undefined;
  savedWet: number | null | undefined;
  savedIntervalMs: number | null | undefined;
}

export interface CalibrationBaseline {
  dry: number;
  wet: number;
  intervalMs: number;
  /** De onde veio a calibração do solo. */
  source: CalibrationSource;
}

function validInterval(ms: number | null | undefined): ms is number {
  return typeof ms === 'number' && Number.isInteger(ms) && ms >= 10_000 && ms <= 3_600_000;
}

/**
 * v5.71.0 (WEB-CAL-02): valores com que o formulário de calibração começa.
 *
 * Antes o formulário lia só `settings.soil_raw_*` do Firestore, que nada atualizava depois do ACK
 * (o AckToFirestore grava em `reported_config`). Resultado visto em 11/12/2026: a placa usava
 * seco 1487 / molhado 1167 e a tela mostrava 3000/1200; e gravar só o intervalo mandaria 3000/1200
 * de volta, apagando a calibração. Agora vale o que a PLACA informa; o Firestore só entra quando o
 * firmware não informa (versões antigas ou sem pacote), e o padrão de fábrica por último.
 */
export function resolveCalibrationBaseline(input: CalibrationBaselineInput): CalibrationBaseline {
  const boardPairOk =
    input.boardDry !== null &&
    input.boardWet !== null &&
    calibrationError(input.boardDry, input.boardWet) === null;
  const savedDry = input.savedDry ?? 0;
  const savedWet = input.savedWet ?? 0;
  const savedPairOk = savedDry > 0 && savedWet > 0 && calibrationError(savedDry, savedWet) === null;

  const intervalMs = validInterval(input.boardIntervalMs)
    ? input.boardIntervalMs
    : validInterval(input.savedIntervalMs)
      ? input.savedIntervalMs
      : TELEMETRY_INTERVAL_DEFAULT_MS;

  if (boardPairOk) {
    return { dry: input.boardDry as number, wet: input.boardWet as number, intervalMs, source: 'board' };
  }
  if (savedPairOk) {
    return { dry: savedDry, wet: savedWet, intervalMs, source: 'site' };
  }
  return { dry: SOIL_RAW_DRY_FACTORY, wet: SOIL_RAW_WET_FACTORY, intervalMs, source: 'factory' };
}
