/**
 * Web v5.64.0 — FW-ACK-7: vagas de confirmação reais (`sys.ack_outbox_free`, firmware 5.30.3+).
 * Bancada 07/12/2026 21:37Z: a 5.30.2 enviava ack_outbox_used=8 (8 registros, quase todos já
 * entregues e reaproveitáveis) e o cartão dizia "0 de 8 vagas livres" com o outbox saudável.
 */
import { describe, expect, it } from 'vitest';
import { parseTelemetryItem } from '../features/telemetry/model/telemetry.schema';
import { describeProtections } from '../features/telemetry/components/StationHealthCard';

const SENSORS = {
  air_temp: '23.41', air_humidity: '99.10', soil_moisture: 0, soil_raw: 3533, soil_fault: false,
  light_level: 2, rain_raw: 4095, rain_pct: 0, rain_detected: false, uv_index: '0.00',
};

function sys(extra: Record<string, unknown>): Record<string, unknown> {
  return {
    fw: '5.30.3', part: 'app1', schema: 3, health: 'ok', uptime_s: 120, heap: 45000, rssi: -70,
    boot_id: 'AAAABBBBCCCCDDDD', boot_count: 2441, session_seq: 1, reset_reason: 'sw_reset', ts_source: 'rtc',
    tele_int_ms: 30000, ack_outbox_pending: 0, ack_outbox_fault: false, flood_rejects: 0, nvs_free: 300,
    ...extra,
  };
}

function prot(extra: Record<string, unknown>) {
  const t = parseTelemetryItem({
    device_id: 'ESP32-AgroSmart-Station-V5', timestamp: 1796679500, telemetry_seq: 245700, sensors: SENSORS, sys: sys(extra),
  });
  expect(t.protections).not.toBeNull();
  return t.protections!;
}

describe('Web v5.64.0 — vagas reais do outbox de confirmações', () => {
  it('WEB-564-01: lê ack_outbox_free quando a estação envia', () => {
    expect(prot({ ack_outbox_used: 8, ack_outbox_free: 6 }).ackOutboxFree).toBe(6);
  });

  it('WEB-564-02: caso da bancada (used=8, free=6) mostra 6 livres e tom ok', () => {
    const d = describeProtections(prot({ ack_outbox_used: 8, ack_outbox_free: 6 }));
    expect(d.items).toContain('Confirmações: 6 de 8 vagas livres');
    expect(d.items.join(' ')).not.toContain('0 de 8');
    expect(d.tone).toBe('ok');
  });

  it('WEB-564-03: firmware antigo (sem free) não afirma "0 vagas livres"', () => {
    const p = prot({ fw: '5.30.2', ack_outbox_used: 8 });
    expect(p.ackOutboxFree).toBeNull();
    const d = describeProtections(p);
    expect(d.items.join(' ')).not.toContain('vagas livres');
    expect(d.items).toContain('Confirmações: 8 de 8 registros guardados (os já entregues são reaproveitados)');
    expect(d.tone).toBe('ok');
  });

  it('WEB-564-04: free=0 vira atenção (próximo LIGAR pode ser recusado)', () => {
    const d = describeProtections(prot({ ack_outbox_used: 8, ack_outbox_free: 0 }));
    expect(d.tone).toBe('warn');
    expect(d.items.some((s) => s.startsWith('Sem vaga livre para confirmação'))).toBe(true);
  });

  it('WEB-564-05: valor fora da faixa é limitado a 0..8', () => {
    expect(describeProtections(prot({ ack_outbox_free: 99 })).items).toContain('Confirmações: 8 de 8 vagas livres');
  });

  it('WEB-564-06: falha do outbox continua alerta e na frente', () => {
    const d = describeProtections(prot({ ack_outbox_free: 3, ack_outbox_fault: true }));
    expect(d.tone).toBe('alert');
    expect(d.items[0]).toContain('LIGAR bloqueado');
  });
});
