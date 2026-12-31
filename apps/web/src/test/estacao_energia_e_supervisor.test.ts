/**
 * Web v5.91.0 — tomada, bateria de reserva e supervisor externo na tela.
 *
 * WEB-BAT-01 e WEB-PWR-TXT-01: campos `sys.pwr_*`, `sys.mains_v`, `sys.battery_*` e motivos do firmware
 * 5.36.0. WEB-WDX-01: `sys.wdx` e `sys.wdx_n` (firmware 5.35.0+). Os pacotes de exemplo seguem o que o
 * firmware monta em `powerFillSys()` e `buildTelemetryJson()`. O ponto mais importante: com a 5.35.3, que
 * não manda energia, a tela fica como era.
 */
import { createElement } from 'react';
import { renderToStaticMarkup } from 'react-dom/server';
import { describe, expect, it } from 'vitest';
import { parseTelemetryItem } from '../features/telemetry/model/telemetry.schema';
import {
  describePower,
  describeSupervisor,
  offlinePowerHint,
  valvePowerBlock,
} from '../features/telemetry/model/stationPower';
import { StationHealthCard } from '../features/telemetry/components/StationHealthCard';
import { assessStationNow, type StationNowInput } from '../features/monitor/model/stationNow';
import { resolveValveStatusLine } from '../features/irrigation/components/valveControlView';
import { isProtectiveRejection, translateValveRejectionReason } from '../features/irrigation/model/command.types';
import {
  formatLogMessage,
  parseActivityLogFromFirestore,
  translateEventReason,
  translateEventResult,
} from '../features/events/model/event.types';
import { isAlertLog, isProtectionLog } from '../features/events/model/logFilters';
import { buildNotifications, type NotificationInput } from '../features/notifications/model/notifications';

const SENSORS = {
  air_temp: '24.10', air_humidity: '61.00', soil_moisture: 48, soil_raw: 2100, soil_fault: false,
  rain_raw: 4095, rain_pct: 0, rain_detected: false,
};
const NOW_MS = 1_798_000_010_000;

function item(extra: Record<string, unknown> = {}) {
  return parseTelemetryItem({
    device_id: 'ESP32-Exemplo', timestamp: 1_798_000_000, telemetry_seq: 10, sensors: SENSORS,
    sys: {
      fw: '5.36.0', part: 'app0', health: 'ok', uptime_s: 5400, heap: 61_000, rssi: -62, boot_count: 12,
      reset_reason: 'poweron', sd_ok: true, rtc_ok: true, aht_ok: true, soil_fault: false, pending_bytes: 0, ...extra,
    },
  });
}

/** O que cada situação manda, como em `powerFillSys()`. */
const MAINS = { pwr_armed: 1, mains_v: 5.02, pwr_src: 'mains', battery_present: true, battery_v: 4.05, battery_pct: 83 };
const BATTERY = { ...MAINS, mains_v: 0.03, pwr_src: 'battery', battery_v: 3.81, battery_pct: 56 };
const BATTERY_LOW = { ...BATTERY, battery_v: 3.48, battery_pct: 20, battery_low: 1 };
const FAULT = { ...BATTERY, battery_v: 4.1, pwr_sense_fault: 1, health: 'alert' };
const UNARMED = { pwr_armed: 0, mains_v: 0.41, battery_present: false };

const card = (extra: Record<string, unknown>) =>
  renderToStaticMarkup(createElement(StationHealthCard, { telemetry: item(extra), timezoneOffset: -3 }));

const now = (extra: Partial<StationNowInput>) =>
  assessStationNow({
    isOnline: true, freshness: 'fresh', hasTelemetry: true, soilMoisture: 48, soilFault: false, rainDetected: false,
    targetMoisture: 55, valveOpen: false, valvePending: false, valveEndsAt: null, otaInProgress: false,
    enableWeatherControl: false, nextRun: null, nowMs: NOW_MS, tzOffset: -3, ...extra,
  });

const notify = (extra: Record<string, unknown>, isOnline = true, recentLogs: NotificationInput['recentLogs'] = null) =>
  buildNotifications({
    device: { id: 'ESP32-Exemplo', isOnline, settings: { timezoneOffset: -3 } } as unknown as NotificationInput['device'],
    telemetry: item(extra), schedules: null, recentLogs, forecast: null, isDemo: true, nowMs: NOW_MS,
  });

describe('firmware 5.35.3 (não manda energia): tela como antes', () => {
  const OLD = { fw: '5.35.3', battery_present: false, wdx: 'absent' };

  it('sem bloco, quadro, linha técnica nem aviso de energia', () => {
    const t = item(OLD);
    expect(t.power).toBeNull();
    expect(describePower(t.power)).toBeNull();
    expect(valvePowerBlock(t.power)).toBeNull();
    const html = card(OLD);
    for (const novo of ['health-power', 'col-span-2', 'Tensão da tomada', 'Tensão da bateria']) expect(html).not.toContain(novo);
    expect(html).toContain('Tudo certo');
    expect(notify(OLD)).toEqual([]);
  });

  it('placa sem o supervisor aparece como "não detectado", sem aviso', () => {
    const html = card(OLD);
    expect(html).toContain('Supervisor externo: não detectado');
    expect(html).toContain('data-tone="neutral"');
  });

  it('versão ainda mais antiga (sem `wdx`) ou recurso desligado: nem o bloco do supervisor', () => {
    expect(item({ fw: '5.34.1' }).supervisor).toBeNull();
    expect(item({ wdx: 'off' }).supervisor).toBeNull();
    expect(item({ wdx: 'valor-novo' }).supervisor).toBeNull();
    expect(card({ fw: '5.34.1' })).not.toContain('Supervisor externo');
  });

  it('convidado antes da GetTelemetry nova: só a bateria chega, e sozinha não vira bloco', () => {
    expect(item({ battery_v: 4.05, battery_pct: 83 }).power).toBeNull();
  });
});

describe('WEB-BAT-01: energia', () => {
  it('desarmada: nenhum aviso (pino solto lê qualquer coisa); as tensões ficam nos detalhes técnicos', () => {
    const t = item({ ...UNARMED, pwr_src: 'battery', pwr_sense_fault: 1, battery_low: 1 });
    expect(t.power).toMatchObject({ armed: false, source: null, senseFault: false });
    expect(describePower(t.power)?.alert).toBeNull();
    expect(valvePowerBlock(t.power)).toBeNull();
    const html = card(UNARMED);
    expect(html).toContain('Tudo certo');
    expect(html).toContain('Energia: ainda não monitorada');
    expect(html).toContain('0,41 V');
    expect(html).not.toContain('col-span-2');  // o quadro do resumo só entra depois de armar
  });

  it('na tomada com a bateria carregada: verde, com a tensão e sem porcentagem', () => {
    const html = card(MAINS);
    expect(html).toContain('Tudo certo');
    expect(html).toContain('bateria de reserva pronta (4,05 V)');
    expect(html).toContain('5,02 V');
    expect(html).not.toContain('83%');
    expect(notify(MAINS)).toEqual([]);
  });

  it('na bateria: atenção com o card fechado, porcentagem e a válvula explicada', () => {
    const t = item(BATTERY);
    expect(t.hardwareAlerts).toEqual([]);  // é estado, não defeito
    expect(valvePowerBlock(t.power)).toBe('battery');
    const html = card(BATTERY);
    expect(html).toContain('Atenção: 1 ponto');
    expect(html).toContain('cerca de 56% (3,81 V)');
    expect(html).toContain('a válvula não abre até a energia voltar');
  });

  it('bateria fraca avisa que a estação vai dormir', () => {
    expect(describePower(item(BATTERY_LOW).power)).toMatchObject({ tone: 'alert' });
    expect(card(BATTERY_LOW)).toContain('deve dormir em breve');
  });

  it('sensor da tomada em defeito: uma vez só, com texto próprio no lugar do alerta genérico', () => {
    const t = item(FAULT);
    expect(t.hardwareAlerts).toHaveLength(1);
    expect(t.hardwareAlerts[0]).toContain('sensor da tomada');
    expect(valvePowerBlock(t.power)).toBe('sensor');
    expect(card(FAULT)).toContain('Atenção: 1 ponto');
    expect(notify(FAULT)).toHaveLength(1);
  });

  it('na tomada, mas sem leitura da bateria ou com ela fraca: aviso', () => {
    expect(describePower(item({ pwr_armed: 1, pwr_src: 'mains', mains_v: 5 }).power)?.alert).toContain('sem leitura');
    expect(describePower(item({ ...MAINS, battery_v: 3.4, battery_low: 1 }).power)?.alert).toContain('enquanto ela carrega');
  });

  it('valores tortos não viram número na tela nem estado inventado', () => {
    const p = item({ pwr_armed: 1, pwr_src: 'solar', mains_v: 'x', battery_v: 1e30, battery_pct: 900 }).power;
    expect(p).toEqual({ armed: true, source: null, senseFault: false, mainsV: null, batteryV: null, batteryPct: null, batteryLow: false });
    expect(describePower(p)).toMatchObject({ tone: 'neutral', alert: null });
    expect(valvePowerBlock(p)).toBeNull();
  });

  it('topo do Monitor: na bateria nunca diz "Tudo certo"; offline ganha a explicação provável', () => {
    expect(now({ powerBlock: 'battery' }).headline).toBe('Estação na bateria');
    expect(now({ powerBlock: 'sensor' }).headline).toBe('Sensor da tomada com defeito');
    expect(now({}).headline).toBe('Tudo certo');
    const hint = offlinePowerHint(item(BATTERY_LOW));
    expect(hint).toContain('deve estar dormindo');
    expect(now({ isOnline: false, offlineHint: hint }).detail).toContain('deve estar dormindo');
    expect(offlinePowerHint(item(MAINS))).toBeNull();
    expect(offlinePowerHint(null)).toBeNull();
  });

  it('linha da válvula avisa parada, e não esconde rega aberta nem recusa recente', () => {
    const base = { isBusy: false, isOnline: true, otaActive: false, confirmationUncertain: false, feedback: null, lastConfirmation: null, powerBlock: 'battery' as const };
    expect(resolveValveStatusLine(base)).toMatchObject({ tone: 'warning' });
    expect(resolveValveStatusLine(base).text).toContain('na bateria');
    expect(resolveValveStatusLine({ ...base, isValveOpen: true, valveEndsAtMs: NOW_MS }).text).toContain('Regando até');
    expect(resolveValveStatusLine({ ...base, feedback: { type: 'warning', message: 'recusa' } }).text).toBe('recusa');
    expect(resolveValveStatusLine({ ...base, powerBlock: null }).tone).toBe('neutral');
  });

  it('sininho: um aviso na bateria, outro quando enfraquece, e só o "offline" quando ela some', () => {
    expect(notify(BATTERY).map((n) => n.id)).toEqual(['state:pwr:battery:ok']);
    expect(notify(BATTERY_LOW).map((n) => n.id)).toEqual(['state:pwr:battery:low']);
    const off = notify(BATTERY_LOW, false);
    expect(off.map((n) => n.id)).toEqual(['state:offline']);
    expect(off[0].body).toContain('deve estar dormindo');
  });
});

describe('WEB-WDX-01: supervisor externo', () => {
  it('vigiando: verde e com a contagem', () => {
    expect(describeSupervisor(item({ wdx: 'ok' }).supervisor)).toMatchObject({ tone: 'ok', alert: null });
    expect(describeSupervisor(item({ wdx: 'ok', wdx_n: 1 }).supervisor)?.items[0]).toContain('1 vez por');
    expect(describeSupervisor(item({ wdx: 'ok', wdx_n: 3 }).supervisor)?.items[0]).toContain('3 vezes por');
  });

  it('"ausente" só vira aviso quando a estação já contou um reinício feito por ele', () => {
    expect(describeSupervisor({ state: 'absent', resets: 0 })?.alert).toBeNull();
    expect(describeSupervisor({ state: 'absent', resets: 2 })?.alert).toContain('parou de responder');
    expect(card({ wdx: 'absent', wdx_n: 2 })).toContain('Atenção: 1 ponto');
  });

  it('irregular e reinício recente avisam no card e no sininho', () => {
    for (const s of ['irregular', 'reset']) {
      expect(card({ wdx: s, wdx_n: 1 })).toContain('Atenção: 1 ponto');
      expect(notify({ wdx: s, wdx_n: 1 }).map((n) => n.id)).toEqual([`state:wdx:${s}:1`]);
    }
  });
});

describe('WEB-PWR-TXT-01: motivos novos em português', () => {
  const log = (reason: string, message = `Comando interrompido (${reason})`) =>
    parseActivityLogFromFirestore(
      { timestamp: new Date(NOW_MS - 60_000), type: 'error', source: 'command', result: 'failed', reason, message, command_id: 'cmd-1' }, 'h1',
    );

  it('nenhum dos três códigos aparece cru', () => {
    for (const r of ['mains_power_lost', 'power_lost', 'ota_on_battery']) {
      expect(translateEventReason(r)).not.toMatch(/_|power|battery/i);
      expect(formatLogMessage(log(r).message)).not.toContain(r);
    }
    expect(formatLogMessage('Válvula acionada por 180 s.')).toBe('Válvula acionada por 3 min.');
    expect(formatLogMessage('Comando interrompido (outro_motivo)')).toContain('(outro_motivo)');
  });

  it('LIGAR recusado é proteção; rega cortada é alerta', () => {
    expect(isProtectiveRejection('mains_power_lost')).toBe(true);
    expect(translateValveRejectionReason('mains_power_lost')).toContain('a válvula não abre');
    expect(translateValveRejectionReason('power_lost')).toContain('fechou a válvula');
    expect(translateEventResult(log('mains_power_lost'))).toBe('Recusado pela proteção da estação');
    expect(translateEventResult(log('power_lost'))).toBe('Rega interrompida: faltou a tomada');
    expect(isAlertLog(log('power_lost'))).toBe(true);
    expect(isProtectionLog(log('power_lost'))).toBe(true);
  });

  it('o sininho conta que a rega não aconteceu, sem código cru', () => {
    const out = notify(MAINS, true, [log('mains_power_lost'), log('power_lost')]);
    expect(out.map((n) => n.title).sort()).toEqual(['Rega interrompida: faltou a tomada', 'Rega recusada: estação sem tomada']);
    for (const n of out) expect(n.body).not.toContain('power_lost');
  });
});
