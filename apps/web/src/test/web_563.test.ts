/**
 * Web v5.63.0 — WEB-52: andamento do OTA no log de diagnóstico exportável.
 * Sequência no formato real do documento `devices/{id}` (ota_status + connection), como no
 * OTA de 07/12: pedido -> falha por prazo -> novo pedido -> retomada -> versão nova.
 */
import { readFileSync } from 'node:fs';
import { resolve } from 'node:path';
import { describe, expect, it } from 'vitest';
import { parseDeviceFromFirestore } from '../features/devices/model/device.schema';
import { createOtaDiagnosticsTracker, otaDiagnosticFields } from '../features/firmware-update/model/otaDiagnostics';

const ts = (iso: string) => ({ toDate: () => new Date(iso) });

function dev(ota: Record<string, unknown>, conn: Record<string, unknown> = {}, id = 'ESP32-AgroSmart-Station-V5') {
  return parseDeviceFromFirestore(
    { online: true, connection: { kind: 'heartbeat', fw: '5.30.0', part: 'app0', ...conn }, ota_status: ota },
    id,
  );
}

describe('Web v5.63.0 — WEB-52 OTA no log de diagnóstico', () => {
  it('WEB-563-01: 1a leitura vira snapshot com os campos do OTA', () => {
    const t = createOtaDiagnosticsTracker();
    const ev = t.observe(dev({ status: 'verified_online', target_version: '5.30.0', updated_at: ts('2026-12-07T19:31:35Z') }))!;
    expect(ev.eventName).toBe('ota.status.snapshot');
    expect(ev.level).toBe('INFO');
    expect(ev.fields.ota_status).toBe('verified_online');
    expect(ev.fields.current_fw).toBe('5.30.0');
    expect(ev.fields.ota_updated_at).toBe('2026-12-07T19:31:35.000Z');
  });

  it('WEB-563-02: presença e outros campos do documento NÃO geram linha', () => {
    const t = createOtaDiagnosticsTracker();
    const ota = { status: 'verified_online', target_version: '5.30.0' };
    t.observe(dev(ota, { kind: 'birth', uptime_ms: 1000 }));
    expect(t.observe(dev(ota, { kind: 'heartbeat', uptime_ms: 300000 }))).toBeNull();
    expect(t.observe(dev(ota, { kind: 'heartbeat', uptime_ms: 600000 }))).toBeNull();
  });

  it('WEB-563-03: sequência real de 07/12 gera uma linha por mudança, com o que mudou', () => {
    const t = createOtaDiagnosticsTracker();
    t.observe(dev({ status: 'verified_online', target_version: '5.30.0' }));
    const pedido = t.observe(dev({ status: 'pending', in_progress: true, target_version: '5.30.1', last_command_id: 'ota-1796674535407-833031' }))!;
    expect(pedido.eventName).toBe('ota.status.changed');
    expect(pedido.fields.changed).toEqual(expect.arrayContaining(['ota_status', 'in_progress', 'target_version', 'command_id']));
    expect((pedido.fields.before as Record<string, unknown>).ota_status).toBe('verified_online');

    const falha = t.observe(dev({ status: 'failed', in_progress: false, target_version: '5.30.1',
      reason: 'ota_http_failed', error: 'wifi_lost_during_ota', last_command_id: 'ota-1796674535407-833031' }))!;
    expect(falha.level).toBe('WARN');
    expect(falha.fields.error).toBe('wifi_lost_during_ota');

    const novo = t.observe(dev({ status: 'started', in_progress: true, target_version: '5.30.1', last_command_id: 'ota-1796675101727-614716' }))!;
    expect(novo.level).toBe('INFO');

    const ok = t.observe(dev({ status: 'verified_online', in_progress: false, target_version: '5.30.1', verified_fw: '5.30.1',
      last_command_id: 'ota-1796675101727-614716' }, { fw: '5.30.1', part: 'app1' }))!;
    expect(ok.fields.current_fw).toBe('5.30.1');
    expect(ok.fields.changed).toEqual(expect.arrayContaining(['ota_status', 'verified_fw', 'current_fw', 'current_partition']));
    expect(t.observe(dev({ status: 'verified_online', in_progress: false, target_version: '5.30.1', verified_fw: '5.30.1',
      last_command_id: 'ota-1796675101727-614716' }, { fw: '5.30.1', part: 'app1' }))).toBeNull();
  });

  it('WEB-563-04: versão trocada por cabo (sem ota_status novo) também aparece', () => {
    const t = createOtaDiagnosticsTracker();
    t.observe(dev({ status: 'verified_online' }));
    const ev = t.observe(dev({ status: 'verified_online' }, { fw: '5.30.2' }))!;
    expect(ev.fields.changed).toEqual(['current_fw']);
  });

  it('WEB-563-05: trocar de estação recomeça do snapshot; null não loga', () => {
    const t = createOtaDiagnosticsTracker();
    expect(t.observe(null)).toBeNull();
    t.observe(dev({ status: 'verified_online' }, {}, 'A'));
    expect(t.observe(dev({ status: 'verified_online' }, {}, 'B'))!.eventName).toBe('ota.status.snapshot');
  });

  it('WEB-563-06: rollback, timeout e não entregue são WARN', () => {
    for (const r of ['ota_rollback', 'ota_no_ack_timeout', 'ota_not_delivered', 'ota_selftest_timeout']) {
      const t = createOtaDiagnosticsTracker();
      expect(t.observe(dev({ status: 'failed', reason: r }))!.level).toBe('WARN');
    }
    expect(Object.keys(otaDiagnosticFields(dev({})))).not.toContain('s3_url');
  });

  it('WEB-563-07: o provedor do app registra no log a cada leitura do documento da estação', () => {
    const p = readFileSync(resolve(__dirname, '../app/providers/AppProviders.tsx'), 'utf-8');
    expect(p).toContain('otaDiagTracker.current.observe(deviceModel)');
    expect(p).toContain('logWebDiagnostic(otaEv.level, otaEv.eventName, otaEv.fields)');
  });
});
