/**
 * =====================================================================================
 * ARQUIVO: src/features/water/model/water.ts
 * PROJETO: AgroSmart Precision System (AgroSmart Precision IoT V5 — Web)
 * DATA DE ATUALIZAÇÃO: 2026-12-17T23:40:00Z (UTC)
 * VERSÃO: v5.85.0 (WEB-WATER-01 / WEB-WATER-03, roadmap docs/roadmap/consumo-de-agua.md, fase 4)
 * PROPÓSITO: Consumo de água ESTIMADO na tela. Só leitura do que a nuvem já grava desde 12/12/2026
 *            (AckToFirestore 5.36.0 e agendador 5.33.0+):
 *              - `devices/{id}.water_config`        calibração em vigor (só o titular lê);
 *              - `devices/{id}/water_daily/{dia}`   total do dia (titular e convidado com sessão);
 *              - `history/{id}.water`               litros de cada rega;
 *              - `history/{id}.extra.water_avoided_l` água que uma agenda pulada não usou.
 *            Funções puras (testadas em src/test/web_585.test.ts). Nunca inventa número: sem
 *            calibração ou sem duração confiável, o litro fica `null` e a tela diz o porquê.
 * =====================================================================================
 */

/**
 * v5.85.0: a válvula de verdade ainda não está ligada (na bancada e no 1º mês do jardim quem acende é
 * um LED). Enquanto for `false`, o site avisa que os litros são o que a rega GASTARIA. Virar para
 * `true` numa manutenção do site depois que a válvula for instalada (igual ao STATION_IN_GARDEN).
 */
export const WATER_VALVE_INSTALLED = false;

/** Faixas iguais às da AckToFirestore e do agendador (`WATER_FLOW_MIN_LPM`..`MAX`). */
export const WATER_FLOW_MIN_LPM = 0.1;
export const WATER_FLOW_MAX_LPM = 60;
/** Teto físico da válvula (900 s) + folga de relógio, igual ao `WATER_MAX_OPEN_S` da Ack. */
export const WATER_MAX_OPEN_S = 960;
/** Dias lidos de `water_daily` (1 consulta; no máximo 30 leituras). */
export const WATER_DAYS_WINDOW = 30;
/** Dias mostrados nas barras do card. */
export const WATER_BAR_DAYS = 7;
/** Uma rega tem no máximo 15 min a 60 L/min = 900 L; um dia, folga larga para lixo no banco. */
const WATER_MAX_DAY_LITERS = 100_000;

const CAL_ID_RE = /^cal-(\d{4})(\d{2})(\d{2})T(\d{2})(\d{2})Z$/;
const DAY_KEY_RE = /^\d{4}-\d{2}-\d{2}$/;

export type WaterMethod = 'hidrometro' | 'balde' | 'emissores' | 'provisorio';
export type WaterOriginClass = 'schedule' | 'manual' | 'button' | 'emergency' | 'guest' | 'other';
export type WaterDurationSource = 'station_monotonic' | 'station_clock' | 'requested' | 'not_opened' | 'unknown';
export type WaterAvoidedCode = 'rain_forecast' | 'rain_sensor' | 'soil_wet';

const METHODS: readonly WaterMethod[] = ['hidrometro', 'balde', 'emissores', 'provisorio'];
const ORIGINS: readonly WaterOriginClass[] = ['schedule', 'manual', 'button', 'emergency', 'guest', 'other'];
const SOURCES: readonly WaterDurationSource[] = ['station_monotonic', 'station_clock', 'requested', 'not_opened', 'unknown'];
export const WATER_AVOIDED_CODES: readonly WaterAvoidedCode[] = ['rain_forecast', 'rain_sensor', 'soil_wet'];

/** Calibração em vigor (`devices/{id}.water_config`, gravada só pelo script do titular). */
export interface WaterConfig {
  flowLpm: number;
  calibrationId: string;
  uncertaintyPct: number;
  provisional: boolean;
  method: WaterMethod | null;
  calibratedAt: Date | null;
}

/** Bloco `water` de uma rega (histórico ou comando). */
export interface WaterUsage {
  valveOpenS: number | null;
  durationSource: WaterDurationSource;
  originClass: WaterOriginClass;
  flowLpm: number | null;
  calibrationId: string | null;
  litersEst: number | null;
  uncertaintyPct: number | null;
  provisional: boolean;
}

/** Total de um dia (`water_daily/{AAAA-MM-DD}`), já com faixas conferidas. */
export interface WaterDay {
  day: string;
  irrigations: number;
  openSeconds: number;
  litersEst: number;
  irrigationsWithoutLiters: number;
  byOrigin: Partial<Record<WaterOriginClass, number>>;
  avoidedLiters: number;
  avoidedByCode: Partial<Record<WaterAvoidedCode, number>>;
  avoidedCount: number;
  calibrationIds: string[];
}

const isNum = (v: unknown): v is number => typeof v === 'number' && Number.isFinite(v);
const nonNeg = (v: unknown, max: number): number => (isNum(v) && v >= 0 && v <= max ? v : 0);
const round1 = (n: number) => Math.round(n * 10) / 10;

function parseTs(v: unknown): Date | null {
  if (v instanceof Date) return Number.isNaN(v.getTime()) ? null : v;
  if (v && typeof v === 'object' && typeof (v as { toDate?: unknown }).toDate === 'function') {
    const d = (v as { toDate: () => Date }).toDate();
    return d instanceof Date && !Number.isNaN(d.getTime()) ? d : null;
  }
  if (typeof v === 'string') {
    const d = new Date(v);
    return Number.isNaN(d.getTime()) ? null : d;
  }
  return null;
}

/** Data (UTC) gravada no próprio ID da calibração: `cal-20261212T0152Z` → 2026-12-12 01:52Z. */
export function calibrationDate(id: unknown): Date | null {
  const m = typeof id === 'string' ? CAL_ID_RE.exec(id) : null;
  if (!m) return null;
  const d = new Date(Date.UTC(+m[1], +m[2] - 1, +m[3], +m[4], +m[5]));
  return Number.isNaN(d.getTime()) || d.getUTCDate() !== +m[3] ? null : d;
}

export function isCalibrationId(id: unknown): id is string {
  return calibrationDate(id) !== null;
}

/** Mesmas regras da `_water_config` da AckToFirestore: calibração inválida = sem calibração. */
export function parseWaterConfig(raw: unknown): WaterConfig | null {
  if (!raw || typeof raw !== 'object') return null;
  const c = raw as Record<string, unknown>;
  const flow = c.flow_lpm;
  if (!isNum(flow) || flow < WATER_FLOW_MIN_LPM || flow > WATER_FLOW_MAX_LPM) return null;
  if (!isCalibrationId(c.calibration_id)) return null;
  const unc = isNum(c.uncertainty_pct) && c.uncertainty_pct >= 0 && c.uncertainty_pct <= 100
    ? Math.round(c.uncertainty_pct)
    : 10;
  const method = METHODS.includes(c.method as WaterMethod) ? (c.method as WaterMethod) : null;
  return {
    flowLpm: Math.round(flow * 100) / 100,
    calibrationId: c.calibration_id,
    uncertaintyPct: unc,
    provisional: c.provisional === true || method === 'provisorio',
    method,
    calibratedAt: parseTs(c.calibrated_at) ?? calibrationDate(c.calibration_id),
  };
}

/** Bloco `water` de uma rega. `null` quando não existe (regas antes de 12/12 ou outro evento). */
export function parseWaterUsage(raw: unknown): WaterUsage | null {
  if (!raw || typeof raw !== 'object') return null;
  const w = raw as Record<string, unknown>;
  const openS = isNum(w.valve_open_s) && Number.isInteger(w.valve_open_s) && w.valve_open_s >= 0 && w.valve_open_s <= WATER_MAX_OPEN_S
    ? w.valve_open_s
    : null;
  const flow = isNum(w.flow_lpm) && w.flow_lpm >= WATER_FLOW_MIN_LPM && w.flow_lpm <= WATER_FLOW_MAX_LPM ? w.flow_lpm : null;
  // Litros só valem com duração e vazão válidas (nunca um número solto, nem negativo)
  const liters = isNum(w.liters_est) && w.liters_est >= 0 && openS !== null && flow !== null
    && w.liters_est <= (flow * WATER_MAX_OPEN_S) / 60 + 0.1
    ? round1(w.liters_est)
    : null;
  const unc = isNum(w.uncertainty_pct) && w.uncertainty_pct >= 0 && w.uncertainty_pct <= 100 ? Math.round(w.uncertainty_pct) : null;
  return {
    valveOpenS: openS,
    durationSource: SOURCES.includes(w.duration_source as WaterDurationSource) ? (w.duration_source as WaterDurationSource) : 'unknown',
    originClass: ORIGINS.includes(w.origin_class as WaterOriginClass) ? (w.origin_class as WaterOriginClass) : 'other',
    flowLpm: flow,
    calibrationId: isCalibrationId(w.calibration_id) ? w.calibration_id : null,
    litersEst: liters,
    uncertaintyPct: unc,
    provisional: w.calibration_provisional === true,
  };
}

/** Água que uma agenda pulada não usou (`extra.water_avoided_l` do agendador 5.33.0+). */
export function parseWaterAvoided(extra: unknown): { liters: number; code: WaterAvoidedCode } | null {
  if (!extra || typeof extra !== 'object') return null;
  const e = extra as Record<string, unknown>;
  const code = e.skip_code as WaterAvoidedCode;
  if (!WATER_AVOIDED_CODES.includes(code)) return null;
  const l = e.water_avoided_l;
  if (!isNum(l) || l <= 0 || l > (WATER_FLOW_MAX_LPM * 900) / 60) return null;
  return { liters: round1(l), code };
}

function parseLitersMap<K extends string>(raw: unknown, keys: readonly K[]): Partial<Record<K, number>> {
  const out: Partial<Record<K, number>> = {};
  if (!raw || typeof raw !== 'object') return out;
  for (const k of keys) {
    const v = (raw as Record<string, unknown>)[k];
    if (isNum(v) && v > 0 && v <= WATER_MAX_DAY_LITERS) out[k] = round1(v);
  }
  return out;
}

/** Documento `water_daily/{AAAA-MM-DD}`. `null` quando o ID não é um dia. */
export function parseWaterDay(day: string, raw: unknown): WaterDay | null {
  if (!DAY_KEY_RE.test(day)) return null;
  const d = (raw && typeof raw === 'object' ? raw : {}) as Record<string, unknown>;
  const avoidedByCode = parseLitersMap(d.avoided_l, WATER_AVOIDED_CODES);
  return {
    day,
    irrigations: Math.trunc(nonNeg(d.irrigations, 10_000)),
    openSeconds: Math.trunc(nonNeg(d.open_seconds, 86_400 * 2)),
    litersEst: round1(nonNeg(d.liters_est_total, WATER_MAX_DAY_LITERS)),
    irrigationsWithoutLiters: Math.trunc(nonNeg(d.irrigations_without_liters, 10_000)),
    byOrigin: parseLitersMap(d.by_origin, ORIGINS),
    avoidedLiters: round1(Object.values(avoidedByCode).reduce((s, v) => s + (v ?? 0), 0)),
    avoidedByCode,
    avoidedCount: Math.trunc(nonNeg(d.avoided_count, 10_000)),
    calibrationIds: Array.isArray(d.calibration_ids) ? d.calibration_ids.filter(isCalibrationId).slice(0, 10) : [],
  };
}

/** Dia (AAAA-MM-DD) no fuso da estação, como a Ack e o agendador gravam o `water_daily`. */
export function stationDayKey(ms: number, tzOffsetHours: number): string {
  const d = new Date(ms + tzOffsetHours * 3_600_000);
  return d.toISOString().slice(0, 10);
}

/** Os `n` dias que terminam hoje (no fuso da estação), do mais antigo ao de hoje. */
export function lastDayKeys(nowMs: number, tzOffsetHours: number, n: number): string[] {
  const keys: string[] = [];
  for (let i = n - 1; i >= 0; i -= 1) keys.push(stationDayKey(nowMs - i * 86_400_000, tzOffsetHours));
  return keys;
}

export interface WaterPeriod {
  liters: number;
  irrigations: number;
  withoutLiters: number;
  avoidedLiters: number;
  avoidedCount: number;
}

export interface WaterSummary {
  today: WaterPeriod;
  week: WaterPeriod;
  month: WaterPeriod;
  /** Barras dos últimos 7 dias (mais antigo → hoje), inclusive dias sem nada. */
  bars: Array<{ day: string; liters: number; avoided: number; isToday: boolean }>;
  /** Litros dos 30 dias por quem pediu a rega (agenda, manual, botão...). */
  byOrigin: Array<{ origin: WaterOriginClass; liters: number }>;
  /** Fração da água prevista que as regras deixaram de usar em 30 dias (0..1) ou null. */
  savedShare: number | null;
  hasAnyData: boolean;
}

function sumPeriod(days: WaterDay[]): WaterPeriod {
  return days.reduce<WaterPeriod>(
    (acc, d) => ({
      liters: round1(acc.liters + d.litersEst),
      irrigations: acc.irrigations + d.irrigations,
      withoutLiters: acc.withoutLiters + d.irrigationsWithoutLiters,
      avoidedLiters: round1(acc.avoidedLiters + d.avoidedLiters),
      avoidedCount: acc.avoidedCount + d.avoidedCount,
    }),
    { liters: 0, irrigations: 0, withoutLiters: 0, avoidedLiters: 0, avoidedCount: 0 },
  );
}

const ORIGIN_ORDER: readonly WaterOriginClass[] = ['schedule', 'manual', 'button', 'emergency', 'guest', 'other'];

export function summarizeWater(days: WaterDay[], nowMs: number, tzOffsetHours: number): WaterSummary {
  const keys30 = lastDayKeys(nowMs, tzOffsetHours, WATER_DAYS_WINDOW);
  const in30 = new Set(keys30);
  const byDay = new Map<string, WaterDay>();
  for (const d of days) if (in30.has(d.day)) byDay.set(d.day, d);
  const todayKey = keys30[keys30.length - 1];
  const keys7 = keys30.slice(-WATER_BAR_DAYS);
  const pick = (ks: string[]) => ks.map((k) => byDay.get(k)).filter((d): d is WaterDay => Boolean(d));
  const month = sumPeriod(pick(keys30));
  const origins = new Map<WaterOriginClass, number>();
  for (const d of pick(keys30)) {
    for (const o of ORIGIN_ORDER) {
      const v = d.byOrigin[o];
      if (v) origins.set(o, round1((origins.get(o) ?? 0) + v));
    }
  }
  const planned = month.liters + month.avoidedLiters;
  return {
    today: sumPeriod(pick([todayKey])),
    week: sumPeriod(pick(keys7)),
    month,
    bars: keys7.map((k) => ({
      day: k,
      liters: byDay.get(k)?.litersEst ?? 0,
      avoided: byDay.get(k)?.avoidedLiters ?? 0,
      isToday: k === todayKey,
    })),
    byOrigin: ORIGIN_ORDER.filter((o) => origins.has(o)).map((o) => ({ origin: o, liters: origins.get(o) as number })),
    savedShare: planned > 0 && month.avoidedLiters > 0 ? month.avoidedLiters / planned : null,
    hasAnyData: month.irrigations > 0 || month.avoidedCount > 0 || month.liters > 0 || month.avoidedLiters > 0,
  };
}

const nf1 = new Intl.NumberFormat('pt-BR', { minimumFractionDigits: 1, maximumFractionDigits: 1 });
const nf0 = new Intl.NumberFormat('pt-BR', { maximumFractionDigits: 0 });

/** "≈ 6,0 L", "≈ 31 L", "≈ 1.240 L". Sempre com "≈": é estimativa, não medição. */
export function formatLiters(liters: number | null | undefined, opts?: { approx?: boolean }): string {
  if (!isNum(liters) || liters < 0) return '—';
  const n = liters < 10 ? nf1.format(liters) : nf0.format(liters);
  return `${opts?.approx === false ? '' : '≈ '}${n} L`;
}

/** "6 L/min", "6,2 L/min". */
export function formatFlow(lpm: number): string {
  return `${Number.isInteger(lpm) ? nf0.format(lpm) : nf1.format(lpm)} L/min`;
}

export function formatOpenTime(seconds: number | null): string {
  if (seconds === null) return 'tempo desconhecido';
  if (seconds < 60) return `${seconds} s`;
  const m = Math.floor(seconds / 60);
  const s = seconds % 60;
  return s === 0 ? `${m} min` : `${m} min ${s} s`;
}

export const ORIGIN_LABEL: Record<WaterOriginClass, string> = {
  schedule: 'Agendas',
  manual: 'Rega pelo site',
  button: 'Botão da caixa',
  emergency: 'Rega de emergência (sem internet)',
  guest: 'Convidado',
  other: 'Outras',
};

export const AVOIDED_LABEL: Record<WaterAvoidedCode, string> = {
  rain_forecast: 'previsão de chuva',
  rain_sensor: 'chuva no sensor',
  soil_wet: 'solo já úmido',
};

const METHOD_TEXT: Record<WaterMethod, string> = {
  hidrometro: 'medida pelo hidrômetro da casa',
  balde: 'medida com balde no ponto de rega',
  emissores: 'medida nos bicos de rega',
  provisorio: 'medida fora do ponto de rega (ex.: na torneira da casa)',
};

const dateFmt = (d: Date, tz: number) => {
  const local = new Date(d.getTime() + tz * 3_600_000);
  const dd = String(local.getUTCDate()).padStart(2, '0');
  const mm = String(local.getUTCMonth() + 1).padStart(2, '0');
  return `${dd}/${mm}/${local.getUTCFullYear()}`;
};

export interface FlowExplanation {
  /** Linha curta: "6 L/min · provisória · ±25 %". */
  headline: string;
  /** Frases da explicação, em ordem. */
  lines: string[];
  provisional: boolean;
}

/**
 * WEB-WATER-03: de onde vem o número. Titular: da calibração em vigor. Convidado (não lê o documento
 * da estação): da última rega com litros no histórico. Sem nenhuma das duas: só a fórmula.
 * Nunca mostra as notas da calibração (só o titular as tem, e nem ele precisa delas aqui).
 */
export function explainFlow(
  source: { config: WaterConfig | null; lastUsage: WaterUsage | null },
  tzOffsetHours: number,
): FlowExplanation {
  const formula = 'Litros = vazão × tempo em que a válvula ficou aberta (medido pela estação).';
  const noSensor = 'Ainda não há sensor de vazão: é uma estimativa. O sensor de verdade entra na fase final da V5.';
  const bench = WATER_VALVE_INSTALLED
    ? null
    : 'Por enquanto a válvula é um LED: os litros mostram quanto a rega gastaria com a vazão abaixo.';
  const cfg = source.config;
  if (cfg) {
    const when = cfg.calibratedAt ? ` em ${dateFmt(cfg.calibratedAt, tzOffsetHours)}` : '';
    const how = cfg.method ? METHOD_TEXT[cfg.method] : 'medida pelo dono da estação';
    return {
      headline: `${formatFlow(cfg.flowLpm)} · ${cfg.provisional ? 'provisória · ' : ''}±${cfg.uncertaintyPct} %`,
      lines: [
        `Vazão de ${formatFlow(cfg.flowLpm)}, ${how}${when}${cfg.provisional ? '. É provisória: será medida de novo no jardim, com a válvula' : ''}.`,
        formula,
        `Margem de erro: ±${cfg.uncertaintyPct} %. ${noSensor}`,
        ...(bench ? [bench] : []),
      ],
      provisional: cfg.provisional,
    };
  }
  const u = source.lastUsage;
  if (u && u.flowLpm !== null) {
    const cal = calibrationDate(u.calibrationId);
    const when = cal ? ` (calibração de ${dateFmt(cal, tzOffsetHours)})` : '';
    const unc = u.uncertaintyPct !== null ? `±${u.uncertaintyPct} %` : 'margem não informada';
    return {
      headline: `${formatFlow(u.flowLpm)} · ${u.provisional ? 'provisória · ' : ''}${unc}`,
      lines: [
        `Vazão de ${formatFlow(u.flowLpm)}, medida pelo dono da estação${when}${u.provisional ? '. É provisória: será medida de novo no jardim, com a válvula' : ''}.`,
        formula,
        `Margem de erro: ${unc}. ${noSensor}`,
        ...(bench ? [bench] : []),
      ],
      provisional: u.provisional,
    };
  }
  return {
    headline: 'vazão ainda não calibrada',
    lines: [formula, noSensor, ...(bench ? [bench] : [])],
    provisional: true,
  };
}

/** Texto do litro de uma rega no histórico ("≈ 6,0 L em 1 min") ou o motivo de não ter litro. */
export function describeUsage(u: WaterUsage): { text: string; hasLiters: boolean } {
  if (u.durationSource === 'not_opened') return { text: 'Válvula não abriu: 0 L', hasLiters: false };
  if (u.litersEst !== null) {
    return { text: `${formatLiters(u.litersEst)} em ${formatOpenTime(u.valveOpenS)}`, hasLiters: true };
  }
  if (u.valveOpenS === null) return { text: 'Litros desconhecidos (sem o tempo exato da rega)', hasLiters: false };
  return { text: `Aberta ${formatOpenTime(u.valveOpenS)} · litros sem calibração`, hasLiters: false };
}

export const DURATION_SOURCE_LABEL: Record<WaterDurationSource, string> = {
  station_monotonic: 'tempo medido pelo relógio interno da estação',
  station_clock: 'horários do início e do fim enviados pela estação',
  requested: 'duração pedida (a rega terminou no prazo)',
  not_opened: 'a válvula não chegou a abrir',
  unknown: 'tempo desconhecido (reinício ou confirmação perdida)',
};
