/**
 * web 5.85.0 — consumo de água na tela (pedido do titular, 17/12/2026; roadmap
 * docs/roadmap/consumo-de-agua.md, fase 4).
 *
 * WEB-WATER-01  card "Água" no Monitor (hoje, 7 dias, água não usada) + litros em cada linha do histórico
 * WEB-WATER-03  "De onde vem esse número?": vazão, data, método, provisória, margem e a fórmula
 * RULES-WATER-01 regras 5.37.0: titular e convidado com sessão LEEM `water_daily`; ninguém grava;
 *               `flow_calibrations` (com notas) continua negado (emulador: R62–R67)
 *
 * Segurança: só leitura. Nenhuma rota nova, nenhuma gravação do site, nenhum dado pessoal: o
 * convidado não lê o documento da estação (não vê `water_config`) nem as notas da calibração.
 */
import { readdirSync, readFileSync } from 'node:fs';
import { resolve } from 'node:path';
import { describe, expect, it } from 'vitest';
import {
  calibrationDate,
  describeUsage,
  explainFlow,
  formatFlow,
  formatLiters,
  formatOpenTime,
  lastDayKeys,
  parseWaterAvoided,
  parseWaterConfig,
  parseWaterDay,
  parseWaterUsage,
  stationDayKey,
  summarizeWater,
  WATER_AVOIDED_CODES,
  WATER_FLOW_MAX_LPM,
  WATER_FLOW_MIN_LPM,
  WATER_MAX_OPEN_S,
  WATER_VALVE_INSTALLED,
  type WaterDay,
} from '../features/water/model/water';
import { waterLogText } from '../features/water/components/WaterLogChip';
import { barLabel } from '../features/water/components/WaterUsageCard';
import { parseActivityLogFromFirestore } from '../features/events/model/event.types';
import { parseDeviceFromFirestore } from '../features/devices/model/device.schema';
import { readFirestoreRules, readLambdaFile } from './repoFiles';

const src = (p: string) => readFileSync(resolve(__dirname, '..', p), 'utf8').replace(/\r\n/g, '\n');

const CFG_RAW = {
  flow_lpm: 6,
  calibration_id: 'cal-20261212T0152Z',
  uncertainty_pct: 25,
  provisional: true,
  method: 'provisorio',
  notes: 'texto que só o titular escreveu',
};

const USAGE_RAW = {
  schema: 1,
  valve_open_s: 60,
  duration_source: 'station_clock',
  origin_class: 'manual',
  flow_lpm: 6,
  calibration_id: 'cal-20261212T0152Z',
  liters_est: 6,
  uncertainty_pct: 25,
  calibration_provisional: true,
  liters_measured: null,
};

// 17/12/2026 15:00 no fuso da estação (-3) = 18:00Z
const NOW = Date.UTC(2026, 11, 17, 18, 0, 0);
const day = (d: string, raw: Record<string, unknown>) => parseWaterDay(d, raw) as WaterDay;

describe('WEB-WATER-01/03 modelo', () => {
  it('WEB-585-01 calibração: mesmas faixas e formato de ID da AckToFirestore; inválida = sem calibração', () => {
    const c = parseWaterConfig(CFG_RAW);
    expect(c).toMatchObject({ flowLpm: 6, calibrationId: 'cal-20261212T0152Z', uncertaintyPct: 25, provisional: true, method: 'provisorio' });
    expect(c?.calibratedAt?.toISOString()).toBe('2026-12-12T01:52:00.000Z');
    expect(parseWaterConfig({ ...CFG_RAW, flow_lpm: 0 })).toBeNull();
    expect(parseWaterConfig({ ...CFG_RAW, flow_lpm: 60.5 })).toBeNull();
    expect(parseWaterConfig({ ...CFG_RAW, flow_lpm: '6' })).toBeNull();
    expect(parseWaterConfig({ ...CFG_RAW, calibration_id: 'cal-2026' })).toBeNull();
    expect(parseWaterConfig({ ...CFG_RAW, calibration_id: 'cal-20261332T0152Z' })).toBeNull();
    expect(parseWaterConfig(null)).toBeNull();
    // margem fora da faixa cai no padrão da Ack (10 %)
    expect(parseWaterConfig({ ...CFG_RAW, uncertainty_pct: 300 })?.uncertaintyPct).toBe(10);
    // a nota nunca chega ao modelo da tela
    expect(JSON.stringify(c)).not.toContain('texto que só o titular escreveu');
  });

  it('WEB-585-02 litros de uma rega só com duração e vazão válidas (nunca inventa)', () => {
    const u = parseWaterUsage(USAGE_RAW);
    expect(u).toMatchObject({ valveOpenS: 60, litersEst: 6, flowLpm: 6, provisional: true, originClass: 'manual', durationSource: 'station_clock' });
    expect(parseWaterUsage({ ...USAGE_RAW, valve_open_s: null })?.litersEst).toBeNull();
    expect(parseWaterUsage({ ...USAGE_RAW, valve_open_s: WATER_MAX_OPEN_S + 1 })?.valveOpenS).toBeNull();
    expect(parseWaterUsage({ ...USAGE_RAW, flow_lpm: null })?.litersEst).toBeNull();
    expect(parseWaterUsage({ ...USAGE_RAW, liters_est: -1 })?.litersEst).toBeNull();
    // litros impossíveis para a vazão máxima × teto da válvula
    expect(parseWaterUsage({ ...USAGE_RAW, liters_est: 5000 })?.litersEst).toBeNull();
    expect(parseWaterUsage({ ...USAGE_RAW, duration_source: 'xpto', origin_class: 'hacker' })).toMatchObject({ durationSource: 'unknown', originClass: 'other' });
    expect(parseWaterUsage(undefined)).toBeNull();
  });

  it('WEB-585-03 água não usada só para chuva e solo úmido (telemetria velha, OTA etc. não contam)', () => {
    expect(parseWaterAvoided({ skip_code: 'soil_wet', water_avoided_l: 3 })).toEqual({ liters: 3, code: 'soil_wet' });
    expect(parseWaterAvoided({ skip_code: 'rain_forecast', water_avoided_l: 6.04 })).toEqual({ liters: 6, code: 'rain_forecast' });
    expect(parseWaterAvoided({ skip_code: 'telemetry_stale', water_avoided_l: 3 })).toBeNull();
    expect(parseWaterAvoided({ skip_code: 'soil_wet' })).toBeNull();
    expect(parseWaterAvoided({ skip_code: 'soil_wet', water_avoided_l: -2 })).toBeNull();
    expect(parseWaterAvoided(null)).toBeNull();
  });

  it('WEB-585-04 total diário: ID tem de ser um dia; valores negativos ou absurdos viram 0', () => {
    expect(parseWaterDay('hoje', {})).toBeNull();
    const d = day('2026-12-17', {
      irrigations: 3, open_seconds: 180, liters_est_total: 18, irrigations_without_liters: 1,
      by_origin: { manual: 6, schedule: 12, invasor: 99 },
      avoided_l: { soil_wet: 3, rain_forecast: 6, telemetry_stale: 50 }, avoided_count: 2,
      calibration_ids: ['cal-20261212T0152Z', 'x'],
    });
    expect(d).toMatchObject({ irrigations: 3, litersEst: 18, irrigationsWithoutLiters: 1, avoidedLiters: 9, avoidedCount: 2 });
    expect(d.byOrigin).toEqual({ manual: 6, schedule: 12 });
    expect(d.calibrationIds).toEqual(['cal-20261212T0152Z']);
    expect(day('2026-12-16', { liters_est_total: -5, irrigations: -1 })).toMatchObject({ litersEst: 0, irrigations: 0 });
  });

  it('WEB-585-05 dia no fuso da estação, como a Ack grava (23:30 de -3 ainda é o mesmo dia)', () => {
    expect(stationDayKey(Date.UTC(2026, 11, 18, 2, 30), -3)).toBe('2026-12-17');
    expect(stationDayKey(Date.UTC(2026, 11, 18, 3, 0), -3)).toBe('2026-12-18');
    const keys = lastDayKeys(NOW, -3, 7);
    expect(keys).toHaveLength(7);
    expect(keys[0]).toBe('2026-12-11');
    expect(keys[6]).toBe('2026-12-17');
  });

  it('WEB-585-06 resumo: hoje, 7 dias, 30 dias, barras com hoje marcado e dias fora da janela ignorados', () => {
    const s = summarizeWater(
      [
        day('2026-12-17', { irrigations: 1, liters_est_total: 6, by_origin: { manual: 6 } }),
        day('2026-12-15', { irrigations: 2, liters_est_total: 12, by_origin: { schedule: 12 }, avoided_l: { soil_wet: 6 }, avoided_count: 1 }),
        day('2026-12-01', { irrigations: 1, liters_est_total: 30, by_origin: { schedule: 30 } }),
        day('2026-10-01', { irrigations: 9, liters_est_total: 999 }), // fora dos 30 dias
      ],
      NOW,
      -3,
    );
    expect(s.today).toMatchObject({ liters: 6, irrigations: 1 });
    expect(s.week).toMatchObject({ liters: 18, irrigations: 3, avoidedLiters: 6 });
    expect(s.month).toMatchObject({ liters: 48, irrigations: 4, avoidedLiters: 6, avoidedCount: 1 });
    expect(s.bars).toHaveLength(7);
    expect(s.bars.filter((b) => b.isToday).map((b) => b.day)).toEqual(['2026-12-17']);
    expect(s.bars.find((b) => b.day === '2026-12-15')).toMatchObject({ liters: 12, avoided: 6 });
    expect(s.byOrigin).toEqual([{ origin: 'schedule', liters: 42 }, { origin: 'manual', liters: 6 }]);
    expect(s.savedShare).toBeCloseTo(6 / 54, 5);
    expect(s.hasAnyData).toBe(true);
    const empty = summarizeWater([], NOW, -3);
    expect(empty.hasAnyData).toBe(false);
    expect(empty.savedShare).toBeNull();
  });

  it('WEB-585-07 números em português e sempre com "≈" (estimativa, não medição)', () => {
    expect(formatLiters(6)).toBe('≈ 6,0 L');
    expect(formatLiters(31.04)).toBe('≈ 31 L');
    expect(formatLiters(1240)).toBe('≈ 1.240 L');
    expect(formatLiters(null)).toBe('—');
    expect(formatFlow(6)).toBe('6 L/min');
    expect(formatFlow(6.2)).toBe('6,2 L/min');
    expect(formatOpenTime(45)).toBe('45 s');
    expect(formatOpenTime(90)).toBe('1 min 30 s');
    expect(formatOpenTime(300)).toBe('5 min');
    expect(calibrationDate('cal-20261212T0152Z')?.toISOString()).toBe('2026-12-12T01:52:00.000Z');
    expect(barLabel('2026-12-17')).toBe('qui 17');
  });

  it('WEB-585-08 explicação da vazão (titular): valor, data no fuso da estação, provisória, margem e fórmula', () => {
    const e = explainFlow({ config: parseWaterConfig(CFG_RAW), lastUsage: null }, -3);
    expect(e.headline).toBe('6 L/min · provisória · ±25 %');
    const all = e.lines.join(' ');
    expect(all).toContain('torneira da casa');
    expect(all).toContain('11/12/2026'); // 12/12 01:52Z = 11/12 22:52 em -3
    expect(all).toContain('vazão × tempo');
    expect(all).toContain('±25 %');
    expect(all).not.toContain('texto que só o titular escreveu');
    expect(e.provisional).toBe(true);
  });

  it('WEB-585-09 explicação (convidado): vem da última rega do histórico; sem nada, só a fórmula', () => {
    const g = explainFlow({ config: null, lastUsage: parseWaterUsage(USAGE_RAW) }, -3);
    expect(g.headline).toBe('6 L/min · provisória · ±25 %');
    expect(g.lines.join(' ')).toContain('calibração de 11/12/2026');
    const none = explainFlow({ config: null, lastUsage: null }, -3);
    expect(none.headline).toBe('vazão ainda não calibrada');
    expect(none.lines.join(' ')).toContain('vazão × tempo');
  });

  it('WEB-585-10 enquanto a válvula for um LED, a tela diz que os litros são uma simulação', () => {
    // virar para true numa manutenção do site depois que a válvula for instalada
    expect(WATER_VALVE_INSTALLED).toBe(false);
    const e = explainFlow({ config: parseWaterConfig(CFG_RAW), lastUsage: null }, -3);
    expect(e.lines.join(' ')).toContain('a válvula é um LED');
    expect(src('features/water/components/WaterUsageCard.tsx')).toContain('data-testid="water-bench-note"');
  });

  it('WEB-585-11 texto de cada rega no histórico (com litros, sem calibração, não abriu, pulada)', () => {
    expect(describeUsage(parseWaterUsage(USAGE_RAW)!)).toEqual({ text: '≈ 6,0 L em 1 min', hasLiters: true });
    expect(describeUsage(parseWaterUsage({ ...USAGE_RAW, flow_lpm: null, liters_est: null })!).text).toBe('Aberta 1 min · litros sem calibração');
    expect(describeUsage(parseWaterUsage({ ...USAGE_RAW, duration_source: 'not_opened', valve_open_s: 0 })!).text).toBe('Válvula não abriu: 0 L');
    expect(describeUsage(parseWaterUsage({ ...USAGE_RAW, duration_source: 'unknown', valve_open_s: null })!).hasLiters).toBe(false);
    expect(waterLogText({ water: null, waterAvoided: { liters: 3, code: 'soil_wet' } })).toEqual({ text: '≈ 3,0 L economizados · solo já úmido', tone: 'saved' });
    expect(waterLogText({ water: null, waterAvoided: null })).toBeNull();
  });

  it('WEB-585-12 o histórico lê `water` (Ack) e `extra.water_avoided_l` (agendador); registro antigo fica igual', () => {
    const rega = parseActivityLogFromFirestore({ type: 'command_execution', source: 'manual', message: 'ok', water: USAGE_RAW }, 'cmd-1');
    expect(rega.water?.litersEst).toBe(6);
    const pulo = parseActivityLogFromFirestore({ type: 'skipped', source: 'schedule', message: 'Solo úmido', extra: { skip_code: 'soil_wet', water_avoided_l: 3 } }, 'cmd-2');
    expect(pulo.waterAvoided).toEqual({ liters: 3, code: 'soil_wet' });
    const antigo = parseActivityLogFromFirestore({ type: 'command_execution', message: 'ok' }, 'cmd-3');
    expect(antigo.water).toBeNull();
    expect(antigo.waterAvoided).toBeNull();
  });

  it('WEB-585-13 calibração no documento do titular; a projeção do convidado não tem (nem o backend copia)', () => {
    expect(parseDeviceFromFirestore({ water_config: CFG_RAW }, 'DEV1').waterConfig?.flowLpm).toBe(6);
    expect(parseDeviceFromFirestore({ settings: {} }, 'DEV1').waterConfig).toBeNull();
    const demoView = readLambdaFile('AgroSmart_V5_SendCommand/sendcommand/demo_view.py');
    expect(demoView).not.toContain('water_config');
    // o card não usa a calibração quando é o convidado (defesa extra, além das regras)
    expect(src('features/water/components/WaterUsageCard.tsx')).toContain('const config = isGuest ? null : device.waterConfig ?? null;');
  });
});

describe('WEB-WATER contrato com a nuvem e segurança', () => {
  it('WEB-585-14 faixas e códigos iguais aos da AckToFirestore e do agendador', () => {
    const ack = readLambdaFile('AgroSmart_V5_AckToFirestore/AgroSmart_V5_AckToFirestore.py');
    const sched = readLambdaFile('AgroSmart_Scheduler_Logic/AgroSmart_Scheduler_Logic.py');
    for (const py of [ack, sched]) {
      expect(py).toMatch(new RegExp(`WATER_FLOW_MIN_LPM = ${WATER_FLOW_MIN_LPM}\\b`));
      expect(py).toMatch(new RegExp(`WATER_FLOW_MAX_LPM = ${WATER_FLOW_MAX_LPM}(\\.0)?\\b`));
      expect(py).toContain('_WATER_CAL_ID_RE = re.compile(r"^cal-[0-9]{8}T[0-9]{4}Z$")');
    }
    expect(ack).toMatch(new RegExp(`WATER_MAX_OPEN_S = ${WATER_MAX_OPEN_S}\\b`));
    expect(sched).toContain(`WATER_AVOIDED_CODES = (${WATER_AVOIDED_CODES.map((c) => `"${c}"`).join(', ')})`);
    // o site lê os mesmos nomes de campo que a nuvem grava
    for (const f of ['liters_est_total', 'irrigations_without_liters', 'by_origin', 'open_seconds']) expect(ack).toContain(`"${f}"`);
    for (const f of ['avoided_l', 'avoided_count', 'water_avoided_l']) expect(sched).toContain(`"${f}"`);
  });

  it('WEB-585-15 regras 5.37.0: water_daily só leitura (titular e convidado com sessão); calibrações negadas', () => {
    const r = readFirestoreRules();
    expect(r).toContain('// VERSAO: v5.37.0');
    const daily = r.slice(r.indexOf('match /water_daily/{dayId}'), r.indexOf('match /flow_calibrations/{calId}'));
    expect(daily).toContain('allow read: if isOwnerOrActiveDemo(deviceId);');
    expect(daily).toContain('allow write: if false;');
    const cal = r.slice(r.indexOf('match /flow_calibrations/{calId}'), r.indexOf('// HISTORY'));
    expect(cal).toContain('allow read, write: if false;');
    // o titular continua só mexendo em `settings` (water_config é do script)
    expect(r).toContain(".affectedKeys().hasOnly(['settings', 'device_id'])");
  });

  it('WEB-585-16 a pasta da água nunca grava no banco e lê no máximo 31 dias por consulta', () => {
    const dir = resolve(__dirname, '..', 'features/water');
    const files: string[] = [];
    const walk = (d: string) => {
      for (const e of readdirSync(d, { withFileTypes: true })) {
        if (e.isDirectory()) walk(resolve(d, e.name));
        else files.push(resolve(d, e.name));
      }
    };
    walk(dir);
    expect(files.length).toBeGreaterThanOrEqual(6);
    for (const f of files) {
      const t = readFileSync(f, 'utf8');
      expect(t, f).not.toMatch(/\b(setDoc|updateDoc|addDoc|deleteDoc|writeBatch|runTransaction)\b/);
    }
    const repo = src('features/water/api/waterRepository.ts');
    expect(repo).toContain("where(documentId(), '>=', fromDay)");
    expect(repo).toContain('limit(WATER_DAYS_WINDOW + 1)');
  });

  it('WEB-585-17 card no Monitor, por estação (trocar de estação recria o card) e com âncora #agua', () => {
    const page = src('pages/MonitorPage.tsx');
    expect(page).toContain('<WaterUsageCard key={selectedDevice.id} device={selectedDevice} isGuest={isDemoUser} />');
    expect(page).toContain('id="agua"');
    expect(src('features/water/hooks/useWaterSummary.ts')).toContain("['water', 'summary', uid ?? 'anon', deviceId ?? 'none', tz]");
    expect(src('features/events/components/EventsTimeline.tsx')).toContain('<WaterLogChip log={log} />');
    expect(src('features/events/components/EventAuditModal.tsx')).toContain('<WaterAuditRows log={log} />');
  });
});
