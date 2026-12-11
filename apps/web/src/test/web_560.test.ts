/**
 * Testes da 5.60.0: OTA "em andamento" com prazo (caso real de 2026-12-06).
 * O pedido OTA foi enviado enquanto a estação reiniciava; a mensagem MQTT se perdeu e o
 * `ota_status` ficou `pending`/`in_progress` para sempre. O servidor soltava a trava em 5 min
 * (`expires_epoch`), mas o site girava na etapa 1 sem fim e ainda travava a válvula na tela.
 */
import { readFileSync } from 'node:fs';
import { resolve } from 'node:path';
import { describe, expect, it } from 'vitest';
import { computeActiveOtaStep, parseDeviceFromFirestore } from '../features/devices/model/device.schema';
import {
  OTA_PHASE_TIMEOUT_MS,
  isOtaEffectivelyActive,
  isOtaStale,
  otaDeadlineMs,
  otaPhase,
} from '../features/firmware-update/model/otaLiveness';
import { buildNotifications } from '../features/notifications/model/notifications';

const NOW = Date.UTC(2026, 11, 6, 5, 51, 53);
const S = (ms: number) => Math.floor(ms / 1000);
const base = {
  inProgress: false, awaitingReboot: false, status: null as string | null, targetVersion: '5.28.1',
  previousVersion: '5.28.0', verifiedFw: null, reason: null as string | null, error: null,
  lastCommandId: 'ota-1', updatedAt: null as Date | null, startedEpoch: null as number | null,
  expiresEpoch: null as number | null,
};
const src = (p: string) => readFileSync(resolve(__dirname, '..', p), 'utf-8');

describe('WEB-560 OTA com prazo', () => {
  it('WEB-560-01 o caso real: pedido sem resposta depois do expires_epoch vira "sem resposta"', () => {
    const ota = { ...base, inProgress: true, status: 'pending', updatedAt: new Date(NOW - 25 * 60_000),
      startedEpoch: S(NOW - 25 * 60_000), expiresEpoch: S(NOW - 20 * 60_000) };
    expect(otaPhase(ota)).toBe('request');
    expect(isOtaStale(ota, NOW)).toBe(true);
    expect(isOtaEffectivelyActive(ota, NOW)).toBe(false);
    expect(computeActiveOtaStep({ otaStatus: ota }, NOW)).toEqual({ currentStep: 1, stateTone: 'error' });
  });

  it('WEB-560-02 pedido dentro do prazo continua em andamento (e mostra até quando)', () => {
    const ota = { ...base, inProgress: true, status: 'pending', updatedAt: new Date(NOW - 60_000),
      expiresEpoch: S(NOW + 4 * 60_000) };
    expect(isOtaEffectivelyActive(ota, NOW)).toBe(true);
    expect(otaDeadlineMs(ota)).toBe(S(NOW + 4 * 60_000) * 1000);
    expect(computeActiveOtaStep({ otaStatus: ota }, NOW)).toEqual({ currentStep: 1, stateTone: 'active' });
  });

  it('WEB-560-03 sem expires_epoch (ex.: visão da Demo), usa 5 min do último sinal', () => {
    const vivo = { ...base, inProgress: true, status: 'received', updatedAt: new Date(NOW - 4 * 60_000) };
    const velho = { ...vivo, updatedAt: new Date(NOW - 6 * 60_000) };
    expect(isOtaStale(vivo, NOW)).toBe(false);
    expect(isOtaStale(velho, NOW)).toBe(true);
  });

  it('WEB-560-04 download e reinício têm 15 min por etapa (acima do pior caso do firmware)', () => {
    const dl = { ...base, inProgress: true, status: 'started', expiresEpoch: S(NOW - 60 * 60_000) };
    expect(isOtaStale({ ...dl, updatedAt: new Date(NOW - 5 * 60_000) }, NOW)).toBe(false); // expires só vale no pedido
    expect(isOtaStale({ ...dl, updatedAt: new Date(NOW - OTA_PHASE_TIMEOUT_MS - 1000) }, NOW)).toBe(true);
    expect(computeActiveOtaStep({ otaStatus: { ...dl, updatedAt: new Date(NOW - 16 * 60_000) } }, NOW))
      .toEqual({ currentStep: 2, stateTone: 'error' });
    const rb = { ...base, awaitingReboot: true, status: 'rebooting', updatedAt: new Date(NOW - 20 * 60_000) };
    expect(otaPhase(rb)).toBe('reboot');
    expect(isOtaEffectivelyActive(rb, NOW)).toBe(false);
    expect(computeActiveOtaStep({ otaStatus: rb }, NOW)).toEqual({ currentStep: 3, stateTone: 'error' });
  });

  it('WEB-560-05 estados finais não têm prazo e não contam como em andamento', () => {
    for (const st of ['failed', 'verified_online', 'rolled_back', 'publish_failed']) {
      const ota = { ...base, status: st, updatedAt: new Date(NOW - 99 * 60_000) };
      expect(otaPhase(ota)).toBe('none');
      expect(isOtaStale(ota, NOW)).toBe(false);
      expect(isOtaEffectivelyActive(ota, NOW)).toBe(false);
    }
  });

  it('WEB-560-06 sem relógio, o comportamento antigo do stepper não muda', () => {
    const ota = { ...base, inProgress: true, status: 'pending', expiresEpoch: S(NOW - 3600_000) };
    expect(computeActiveOtaStep({ otaStatus: ota })).toEqual({ currentStep: 1, stateTone: 'active' });
  });

  it('WEB-560-07 lê started_epoch e expires_epoch do Firestore', () => {
    const d = parseDeviceFromFirestore(
      { ota_status: { in_progress: true, status: 'pending', started_epoch: 1796535000, expires_epoch: 1796535300 } },
      'D1',
    );
    expect(d.otaStatus.startedEpoch).toBe(1796535000);
    expect(d.otaStatus.expiresEpoch).toBe(1796535300);
    const vazio = parseDeviceFromFirestore({ ota_status: {} }, 'D1');
    expect(vazio.otaStatus.expiresEpoch).toBeNull();
  });

  it('WEB-560-08 o sino troca "em andamento" por "sem resposta" quando o prazo vence', () => {
    const mk = (expiresEpoch: number) => ({
      id: 'D1', isOnline: true, settings: { enableWeatherControl: false }, hasUpdateAvailable: false,
      otaStatus: { ...base, inProgress: true, status: 'pending', updatedAt: new Date(NOW - 10 * 60_000), expiresEpoch },
    }) as never;
    const ids = (dev: never) => buildNotifications({ device: dev, telemetry: null, schedules: [], forecast: null,
      isDemo: false, recentLogs: [], nowMs: NOW }).map((n) => n.id);
    const velho = ids(mk(S(NOW - 60_000)));
    expect(velho.some((i) => i.startsWith('state:otastale:'))).toBe(true);
    expect(velho.some((i) => i.startsWith('state:otaprog:'))).toBe(false);
    const vivo = ids(mk(S(NOW + 60_000)));
    expect(vivo.some((i) => i.startsWith('state:otaprog:'))).toBe(true);
    expect(vivo.some((i) => i.startsWith('state:otastale:'))).toBe(false);
  });

  it('WEB-560-09 painel, válvula e Monitor usam o prazo (ninguém mais lê in_progress cru)', () => {
    const painel = src('features/firmware-update/components/OtaExecutivePanel.tsx');
    expect(painel).toContain('isOtaEffectivelyActive(device.otaStatus, nowMs)');
    expect(painel).toContain("'Sem resposta'");
    expect(painel).toContain('computeActiveOtaStep(device, nowMs)');
    expect(painel).toMatch(/acabou de reiniciar a esta[çc][ãa]o/);
    expect(src('features/irrigation/components/ValveControlCard.tsx')).toContain('isOtaEffectivelyActive(device.otaStatus');
    expect(src('features/monitor/components/StationNowCard.tsx')).toContain('isOtaEffectivelyActive(device.otaStatus, nowMs)');
    for (const f of ['features/irrigation/components/ValveControlCard.tsx', 'features/monitor/components/StationNowCard.tsx',
      'features/notifications/model/notifications.ts']) {
      expect(src(f), f).not.toMatch(/otaStatus\??\.inProgress\s*(\|\||\)|,)/);
    }
  });

  it('WEB-560-10 versão 5.60.0 ou mais nova', () => {
    // 5.70.0: a linha 5.6x acabou; o que este teste prende é que a versão nunca volta para antes da 5.60.0
    const pkg = JSON.parse(readFileSync(resolve(__dirname, '../../package.json'), 'utf-8'));
    expect(pkg.version).toMatch(/^\d+\.\d+\.\d+$/);
    const [maj, min] = String(pkg.version).split('.').map(Number);
    expect(maj > 5 || (maj === 5 && min >= 60)).toBe(true);
  });
});
