/**
 * Web v5.62.0 — SD-3a (cartão de memória) e WEB-51 (modo seguro, I²C, sensor travado).
 * Amostras no formato real da telemetria: 5.30.1 (schema 3, contadores de erro ausentes
 * quando zero), 5.30.0 (schema 2) e 5.29.x (sem os campos do cartão).
 */
import { createElement } from 'react';
import { renderToStaticMarkup } from 'react-dom/server';
import { describe, expect, it } from 'vitest';
import { parseTelemetryItem } from '../features/telemetry/model/telemetry.schema';
import {
  describeRecovery,
  describeStorage,
  HIST_RETENTION_DAYS,
  STORAGE_WARN_USED_PCT,
} from '../features/telemetry/model/stationStorage';
import { describeProtections, StationHealthCard } from '../features/telemetry/components/StationHealthCard';
import { parseActivityLogFromFirestore, translateEventReason } from '../features/events/model/event.types';
import { translateValveRejectionReason } from '../features/irrigation/model/command.types';
import { GLOSSARY } from '../shared/glossary';

const SENSORS = {
  air_temp: '23.41', air_humidity: '99.10', soil_moisture: 0, soil_raw: 3533, soil_fault: false,
  light_level: 2, rain_raw: 4095, rain_pct: 0, rain_detected: false, uv_index: '0.00',
};

/** Linha típica da 5.30.1 (schema 3): contadores de erro zerados NÃO vêm. */
function sys5301(extra: Record<string, unknown> = {}): Record<string, unknown> {
  return {
    fw: '5.30.1', part: 'app1', schema: 3, health: 'ok', uptime_s: 798, heap: 45784, rssi: -75,
    boot_id: '329F7EBD0C842923', boot_count: 2440, session_seq: 1, reset_reason: 'sw_reset', ts_source: 'rtc',
    tele_int_ms: 30000, soil_dry: 3000, soil_wet: 1200, wifi_disc: 0, mqtt_reconn: 0, aht_err: 0,
    ack_outbox_pending: 0, ack_outbox_used: 1, ack_outbox_fault: false, flood_rejects: 0, nvs_free: 310,
    sd_ok: true, rtc_ok: true, aht_ok: true, soil_fault: false, sd_boot_try: 1, heap_min: 16412,
    heap_blk: 34804, heap_min_up: 15, sd_free_mb: 229, sd_used_pct: 3, hist_days: 158,
    valve_state: 0, battery_present: false, disp: 0, disp_def: 0, disp_left_s: 0, btn_min: 1,
    tel_unconf: 5, tel_resent: 14, pending_bytes: 0, pending_off: 133066, pending_seg_r: 2, pending_seg_w: 2,
    ...extra,
  };
}

function item(sys: Record<string, unknown>) {
  return parseTelemetryItem({
    device_id: 'ESP32-AgroSmart-Station-V5', timestamp: 1796675579, telemetry_seq: 245571, sensors: SENSORS, sys,
  });
}

describe('Web v5.62.0 — telemetria schema 3 (firmware 5.30.1)', () => {
  it('WEB-562-01: contadores ausentes valem 0 e nada vira alerta', () => {
    const t = item(sys5301());
    expect(t.sdErrors).toBe(0);
    expect(t.corruptLines).toBe(0);
    expect(t.rainInterlocks).toBe(0);
    expect(t.hardwareAlerts).toEqual([]);
    expect(t.hasHardwareFault).toBe(false);
    expect(t.protections).not.toBeNull(); // flood_rejects continua presente
    expect(t.protections!.ackWriteFail).toBe(0);
    expect(t.localControls!.btnFault).toBe(0); // btn_fault ausente = 0
    expect(t.storage).toEqual({
      freeMb: 229, usedPct: 3, histDays: 158, histDeleted: 0, pendingBytes: 0, unconfirmedLines: 5,
      verifyFails: 0, repairs: 0, lost: 0, writeErrors: 0, queueFull: 0,
    });
    expect(t.recovery).toEqual({
      safeMode: null, crashStreak: 0, i2cErrors: 0, i2cRecoveries: 0, ahtFrozen: false, telemetryTrimmed: 0, crashSlow: 0,
    });
    expect(describeRecovery(t.recovery)).toBeNull();
  });

  it('WEB-562-02: firmware 5.29.x (sem campos do cartão) não mostra o bloco', () => {
    const s = sys5301();
    delete s.sd_free_mb; delete s.sd_used_pct; delete s.hist_days;
    s.sd_vfail = 0; s.sd_err = 0;
    expect(item(s).storage).toBeNull();
  });

  it('WEB-562-03: proteções seguem iguais com os contadores omitidos', () => {
    const t = item(sys5301());
    const p = describeProtections(t.protections!);
    expect(p.tone).toBe('ok');
    // v5.64.0: sem ack_outbox_free (fw <= 5.30.2) mostra registros guardados, não "vagas livres".
    expect(p.items.join(' | ')).toContain('1 de 8 registros guardados');
  });
});

describe('Web v5.62.0 — SD-3a cartão de memória', () => {
  it('WEB-562-04: estado normal: verde, uso, histórico e fila', () => {
    const t = item(sys5301({ hist_del: 51 }));
    const s = describeStorage(t.storage!, t.sdOk);
    expect(s.tone).toBe('ok');
    expect(s.usedPct).toBe(3);
    expect(s.headline).toBe('Cartão de memória OK');
    expect(s.items[0]).toBe('Uso: 3% • 229 MB livres');
    expect(s.items[1]).toBe(`Histórico: 158 dias guardados (máx. ${HIST_RETENTION_DAYS}) • 51 dias antigos apagados desde o boot`);
    expect(s.items[2]).toBe('Fila de envio: 0 B (Sincronizado) • 5 leituras aguardando confirmação');
  });

  it('WEB-562-05: gravações corrigidas aparecem sem virar alerta (HW-04)', () => {
    const t = item(sys5301({ sd_vfail: 15, sd_repair: 15 }));
    const s = describeStorage(t.storage!, t.sdOk);
    expect(s.tone).toBe('ok');
    expect(s.items).toContain('Conferência das gravações: 15 falhas corrigidas automaticamente desde o boot');
  });

  it('WEB-562-06: quase cheio, fila cheia e erros de gravação = âmbar', () => {
    const cheio = item(sys5301({ sd_used_pct: STORAGE_WARN_USED_PCT, sd_free_mb: 47 }));
    expect(describeStorage(cheio.storage!, true).tone).toBe('warn');
    expect(describeStorage(cheio.storage!, true).headline).toContain('limpeza automática');
    const fila = item(sys5301({ q_full: 2 }));
    expect(describeStorage(fila.storage!, true).tone).toBe('warn');
    const err = item(sys5301({ sd_err: 3 }));
    expect(describeStorage(err.storage!, true).tone).toBe('warn');
    expect(describeStorage(err.storage!, true).items).toContain('3 erros de gravação desde o boot');
  });

  it('WEB-562-07: perda na fila ou cartão fora = vermelho e alerta de hardware', () => {
    const t = item(sys5301({ sd_lost: 1 }));
    expect(describeStorage(t.storage!, t.sdOk).tone).toBe('alert');
    expect(t.hardwareAlerts.some((a) => a.includes('1 trecho(s) da fila do cartão perdidos'))).toBe(true);
    const fora = item(sys5301({ sd_ok: false }));
    expect(describeStorage(fora.storage!, fora.sdOk).headline).toBe('Cartão de memória indisponível');
  });

  it('WEB-562-08: valores estranhos não quebram (negativo, texto, acima de 100%)', () => {
    const t = item(sys5301({ sd_used_pct: 140, sd_free_mb: -5, hist_days: 'x', hist_del: -2 }));
    expect(t.storage!.usedPct).toBe(100);
    expect(t.storage!.freeMb).toBeNull();
    expect(t.storage!.histDays).toBeNull();
    expect(t.storage!.histDeleted).toBe(0);
    expect(describeStorage(t.storage!, true).items[0]).toBe('Uso: 100%');
  });
});

describe('Web v5.62.0 — WEB-51 modo seguro e autodiagnóstico', () => {
  it('WEB-562-09: modo seguro por reinícios mostra a causa (não o alerta genérico)', () => {
    const t = item(sys5301({ health: 'alert', safe: 'crash', crash_streak: 3 }));
    expect(t.hasHardwareFault).toBe(true);
    expect(t.recovery.safeMode).toBe('crash');
    expect(t.hardwareAlerts[0]).toContain('reinícios anormais em série');
    expect(t.hardwareAlerts.some((a) => a.includes('alerta geral'))).toBe(false);
    const pw = item(sys5301({ health: 'alert', safe: 'power' }));
    expect(pw.hardwareAlerts[0]).toContain('energia instável');
    expect(item(sys5301({ safe: 'qualquer' })).recovery.safeMode).toBeNull();
  });

  it('WEB-562-10: sensor do ar travado vira alerta com explicação', () => {
    const t = item(sys5301({ aht_frozen: 1 }));
    expect(t.recovery.ahtFrozen).toBe(true);
    expect(t.hardwareAlerts.some((a) => a.includes('possivelmente travado'))).toBe(true);
  });

  it('WEB-562-11: autodiagnóstico conta I²C, reinícios e campos omitidos', () => {
    const r = describeRecovery(item(sys5301({ i2c_err: 6, i2c_rec: 1, crash_streak: 1, tel_trim: 2 })).recovery)!;
    expect(r.tone).toBe('warn');
    expect(r.items).toEqual([
      'Barramento I²C: 1 recuperação automática desde o boot',
      '1 reinício anormal recente (modo seguro a partir de 3 seguidos)',
      '2 campos de diagnóstico omitidos para a leitura caber no cartão',
    ]);
    const so = describeRecovery(item(sys5301({ i2c_err: 2 })).recovery)!;
    expect(so.tone).toBe('ok');
    expect(so.items).toEqual(['Barramento I²C: 2 falhas de leitura desde o boot']);
  });

  it('WEB-562-12: station_unstable traduzido, é alerta e explica a recusa', () => {
    expect(translateEventReason('station_unstable')).toContain('modo seguro');
    expect(translateEventReason('crash_loop_safe_mode')).toContain('modo seguro');
    const log = parseActivityLogFromFirestore(
      { type: 'command_execution', source: 'system', reason: 'station_unstable' }, // sem result: só o motivo decide
      'x-1',
    );
    expect(log.isSecurityOrAlert).toBe(true);
    expect(translateValveRejectionReason('station_unstable')).toContain('desligar continua liberado');
    expect(translateValveRejectionReason('power_unstable')).toContain('energia instável');
  });

  it('WEB-562-13: glossário tem os termos novos', () => {
    expect(GLOSSARY.cartaoMemoria.term).toBe('Cartão de memória');
    expect(GLOSSARY.autodiagnostico.text.length).toBeGreaterThan(20);
  });
});

describe('Web v5.62.0 — card Saúde da estação renderiza os blocos novos', () => {
  it('WEB-562-14: com cartão e autodiagnóstico; sem eles quando o firmware não envia', () => {
    const html = renderToStaticMarkup(
      createElement(StationHealthCard, { telemetry: item(sys5301({ i2c_rec: 1 })), timezoneOffset: -3 }),
    );
    expect(html).toContain('data-testid="health-storage"');
    expect(html).toContain('Cartão de memória OK');
    expect(html).toContain('aria-valuenow="3"');
    expect(html).toContain('data-testid="health-recovery"');
    const s = sys5301();
    delete s.sd_free_mb; delete s.sd_used_pct; delete s.hist_days;
    const antigo = renderToStaticMarkup(createElement(StationHealthCard, { telemetry: item(s), timezoneOffset: -3 }));
    expect(antigo).not.toContain('health-storage');
    expect(antigo).not.toContain('health-recovery');
  });
});
