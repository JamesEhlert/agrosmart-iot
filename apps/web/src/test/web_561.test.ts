/**
 * Testes da 5.61.0: OTA só para estação pronta (WEB-49), trava de envio (WEB-48) e pedido
 * antigo com a versão já instalada (WEB-50). Caso real de 2026-12-06: o 2º pedido saiu 26 s
 * depois de a estação voltar de um reinício (birth 06:06:39Z) e se perdeu no reinício seguinte.
 */
import { readFileSync } from 'node:fs';
import { resolve } from 'node:path';
import { describe, expect, it } from 'vitest';
import {
  computeActiveOtaStep,
  isOtaSupersededByInstalledFw,
  parseDeviceFromFirestore,
} from '../features/devices/model/device.schema';
import { OTA_SEND_LOCK_MS, otaStationReadiness } from '../features/firmware-update/model/otaLiveness';
import { translateEventReason } from '../features/events/model/event.types';
import { buildNotifications } from '../features/notifications/model/notifications';

const NOW = Date.UTC(2026, 11, 6, 6, 7, 5);
const S = (ms: number) => Math.floor(ms / 1000);
const src = (p: string) => readFileSync(resolve(__dirname, '..', p), 'utf-8');
const ota = (o: Record<string, unknown>) => ({
  inProgress: false, awaitingReboot: false, status: null, targetVersion: '5.28.1', previousVersion: '5.28.0',
  verifiedFw: null, reason: null, error: null, lastCommandId: 'ota-1', updatedAt: null,
  startedEpoch: null, expiresEpoch: null, ...o,
}) as never;

describe('WEB-561 OTA só para estação pronta', () => {
  it('WEB-561-01 caso real: 26 s depois do birth a estação ainda não está pronta', () => {
    const r = otaStationReadiness({ isOnline: true, connectionKind: 'birth',
      connectionUpdatedAt: new Date(NOW - 26_000), uptimeMs: 3_000 }, NOW);
    expect(r.ready).toBe(false);
    expect(r.reason).toBe('starting');
    expect(r.readyAtMs).toBe(NOW - 26_000 + 30_000);
  });

  it('WEB-561-02 estável, offline e campos ausentes', () => {
    expect(otaStationReadiness({ isOnline: true, connectionKind: 'heartbeat',
      connectionUpdatedAt: new Date(NOW - 60_000), uptimeMs: 3_600_000 }, NOW).ready).toBe(true);
    expect(otaStationReadiness({ isOnline: false }, NOW)).toEqual({ ready: false, reason: 'offline', readyAtMs: null });
    expect(otaStationReadiness({ isOnline: true }, NOW).ready).toBe(true);
    expect(otaStationReadiness({ isOnline: true, connectionKind: 'birth',
      connectionUpdatedAt: new Date(NOW - 45_000), uptimeMs: 2_000 }, NOW).ready).toBe(true);
  });

  it('WEB-561-03 lê kind, updatedAt e uptime_ms da presença', () => {
    const d = parseDeviceFromFirestore({ online: true, connection: { kind: 'birth', uptime_ms: 4200,
      updatedAt: { toDate: () => new Date(S(NOW - 10_000) * 1000) } } }, 'D1');
    expect(d.connectionKind).toBe('birth');
    expect(d.uptimeMs).toBe(4200);
    expect(d.connectionUpdatedAt?.getTime()).toBe(S(NOW - 10_000) * 1000);
  });

  it('WEB-561-04 painel usa a prontidão, a trava de envio e traduz as recusas do servidor', () => {
    const p = src('features/firmware-update/components/OtaExecutivePanel.tsx');
    expect(p).toContain('readiness.ready &&');
    expect(p).toContain('setSentAtMs(Date.now())');
    expect(p).toContain("reason === 'ota_station_starting'");
    expect(p).toContain("reason === 'ota_station_offline'");
    expect(OTA_SEND_LOCK_MS).toBeGreaterThanOrEqual(15_000);
  });

  it('WEB-561-05 motivos novos do servidor têm texto em português', () => {
    for (const r of ['ota_not_delivered', 'ota_no_ack_timeout', 'ota_station_offline', 'ota_station_starting']) {
      expect(translateEventReason(r)).not.toMatch(/não informado|ota_/i);
    }
  });
});

describe('WEB-561 versão já instalada (WEB-50)', () => {
  it('WEB-561-06 pedido falho/vencido com a versão alvo instalada = concluído', () => {
    const falho = ota({ status: 'failed', reason: 'ota_not_delivered' });
    expect(isOtaSupersededByInstalledFw(falho, '5.28.1', NOW)).toBe(true);
    expect(computeActiveOtaStep({ otaStatus: falho, currentFw: '5.28.1' }, NOW)).toEqual({ currentStep: 4, stateTone: 'success' });
    const vencido = ota({ inProgress: true, status: 'pending', expiresEpoch: S(NOW - 60_000), updatedAt: new Date(NOW - 400_000) });
    expect(isOtaSupersededByInstalledFw(vencido, '5.29.0', NOW)).toBe(true);
  });

  it('WEB-561-07 não mascara falha real nem OTA em andamento', () => {
    expect(isOtaSupersededByInstalledFw(ota({ status: 'failed' }), '5.28.0', NOW)).toBe(false);
    const andamento = ota({ inProgress: true, status: 'started', updatedAt: new Date(NOW - 10_000) });
    expect(isOtaSupersededByInstalledFw(andamento, '5.28.1', NOW)).toBe(false);
    expect(isOtaSupersededByInstalledFw(ota({ status: 'verified_online' }), '5.28.1', NOW)).toBe(false);
  });

  it('WEB-561-08 o sino não avisa "sem resposta" se a versão já está instalada', () => {
    const dev = (fw: string) => ({ id: 'D1', isOnline: true, settings: { enableWeatherControl: false },
      hasUpdateAvailable: false, currentFw: fw, availableOta: { version: '5.28.1' }, state: { valveOpen: false },
      otaStatus: ota({ inProgress: true, status: 'pending', expiresEpoch: S(NOW - 60_000), updatedAt: new Date(NOW - 400_000) }),
    }) as never;
    const ids = (d: never) => buildNotifications({ device: d, telemetry: null, schedules: [], forecast: null,
      isDemo: false, recentLogs: [], nowMs: NOW }).map((n) => n.id);
    expect(ids(dev('5.28.1')).some((i) => i.startsWith('state:otastale:'))).toBe(false);
    expect(ids(dev('5.28.0')).some((i) => i.startsWith('state:otastale:'))).toBe(true);
  });
});

describe('WEB-561 versão', () => {
  it('WEB-561-09 versão 5.61.0 ou mais nova', () => {
    // 5.70.0: a linha 5.6x acabou; o que este teste prende é que a versão nunca volta para antes da 5.61.0
    const pkg = JSON.parse(readFileSync(resolve(__dirname, '../../package.json'), 'utf-8'));
    expect(pkg.version).toMatch(/^\d+\.\d+\.\d+$/);
    const [maj, min] = String(pkg.version).split('.').map(Number);
    expect(maj > 5 || (maj === 5 && min >= 61)).toBe(true);
  });
});
