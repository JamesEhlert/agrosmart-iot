/**
 * Testes da 5.66.0 (WEB-06): o convidado lê só a projeção sanitizada `history_guest`
 * (regras do Firestore v5.33.0 negam `history` a ele). O titular continua em `history`,
 * e a exclusão do titular apaga a cópia do convidado no mesmo lote.
 */
import { readFileSync } from 'node:fs';
import { resolve } from 'node:path';
import { beforeEach, describe, expect, it, vi } from 'vitest';

const fsMock = vi.hoisted(() => ({
  collections: [] as string[],
  deletes: [] as string[],
  commits: 0,
}));

vi.mock('firebase/firestore', async (orig) => {
  const actual = await orig<typeof import('firebase/firestore')>();
  return {
    ...actual,
    collection: (_db: unknown, ...parts: string[]) => {
      fsMock.collections.push(parts.join('/'));
      return { path: parts.join('/') };
    },
    doc: (_db: unknown, ...parts: string[]) => ({ path: parts.join('/') }),
    query: (col: { path: string }) => col,
    where: () => ({}),
    orderBy: () => ({}),
    limit: () => ({}),
    startAfter: () => ({}),
    getDocs: async () => ({ docs: [], empty: true }),
    getCountFromServer: async () => ({ data: () => ({ count: 7 }) }),
    writeBatch: () => ({
      delete: (ref: { path: string }) => { fsMock.deletes.push(ref.path); },
      commit: async () => { fsMock.commits += 1; },
    }),
  };
});

import {
  countActivityLogsInRange,
  deleteActivityLogs,
  fetchActivityLogsPage,
  findActivityLogsByOperationId,
  historyCollectionName,
} from '../features/events/api/eventRepository';
import { parseActivityLogFromFirestore, translateEventReason } from '../features/events/model/event.types';
import { auditEventResult, classifyAuditEvent } from '../features/events/model/auditPresentation';
import { runAdaptiveDeletion } from '../features/events/model/logFilters';

const src = (p: string) => readFileSync(resolve(__dirname, '..', p), 'utf8').replace(/\r\n/g, '\n');
const DEV = 'ESP32-AgroSmart-Station-V5';

beforeEach(() => {
  fsMock.collections = [];
  fsMock.deletes = [];
  fsMock.commits = 0;
});

describe('WEB-566 histórico do convidado (WEB-06)', () => {
  it('WEB-566-01 coleção por perfil: convidado → history_guest; titular → history', () => {
    expect(historyCollectionName(true)).toBe('history_guest');
    expect(historyCollectionName(false)).toBe('history');
  });

  it('WEB-566-02 todas as consultas do convidado vão para history_guest (página, contagem, busca)', async () => {
    await fetchActivityLogsPage({ deviceId: DEV, pageSize: 5, guest: true });
    await countActivityLogsInRange(DEV, { from: new Date(0), to: null }, true);
    await findActivityLogsByOperationId(DEV, 'demo-1796745000000-cd34', true);
    expect(fsMock.collections).toEqual([
      `devices/${DEV}/history_guest`,
      `devices/${DEV}/history_guest`,
      `devices/${DEV}/history_guest`,
    ]);
  });

  it('WEB-566-03 titular (padrão) continua lendo o histórico completo', async () => {
    await fetchActivityLogsPage({ deviceId: DEV, pageSize: 5 });
    expect(await countActivityLogsInRange(DEV, { from: null, to: null })).toBe(7);
    await findActivityLogsByOperationId(DEV, 'app-1');
    expect(fsMock.collections.every((c) => c === `devices/${DEV}/history`)).toBe(true);
    expect(fsMock.collections).toHaveLength(3);
  });

  it('WEB-566-04 exclusão do titular apaga o log e a cópia do convidado no MESMO lote', async () => {
    const logs = ['cmd-a', 'cmd-b'].map((id) =>
      parseActivityLogFromFirestore({ type: 'command_execution', source: 'manual', message: 'x', timestamp: new Date() }, id),
    );
    const res = await deleteActivityLogs(DEV, logs);
    expect(res.deleted).toBe(2);
    expect(fsMock.commits).toBe(1);
    expect(fsMock.deletes).toEqual([
      `devices/${DEV}/history/cmd-a`,
      `devices/${DEV}/history_guest/cmd-a`,
      `devices/${DEV}/history/cmd-b`,
      `devices/${DEV}/history_guest/cmd-b`,
    ]);
  });

  it('WEB-566-05 lote adaptativo nunca passa de 240 ids (2 exclusões cada < 500 do Firestore)', async () => {
    const sizes: number[] = [];
    const ids = Array.from({ length: 1000 }, (_, i) => `id-${i}`);
    await runAdaptiveDeletion(ids, async (chunk) => { sizes.push(chunk.length); }, { initialBatch: 450 });
    expect(Math.max(...sizes)).toBe(240);
    expect(sizes.reduce((a, b) => a + b, 0)).toBe(1000);
  });

  it('WEB-566-06 página do convidado, linha do tempo e sininho passam o perfil adiante', () => {
    expect(src('pages/LogsPage.tsx')).toContain('guestView={isDemoUser}');
    expect(src('features/events/components/EventsTimeline.tsx')).toMatch(/guest: guestView,/);
    const hook = src('features/events/hooks/useLogBrowser.ts');
    expect(hook).toContain('countActivityLogsInRange(deviceId, range, guest)');
    expect(hook).toContain('findActivityLogsByOperationId(deviceId, operationId, guest)');
    expect(hook).toMatch(/fetchActivityLogsPage\(\{[\s\S]*?guest,[\s\S]*?\}\)/);
    const notif = src('features/notifications/hooks/useNotifications.ts');
    expect(notif).toContain('guest: isDemo,');
    expect(notif).toContain("isDemo ? 'guest' : 'owner'");
  });

  it('WEB-566-07 nenhum código do site lê `history` sem passar pela escolha de coleção', () => {
    const repo = src('features/events/api/eventRepository.ts').replace(/\/\*[\s\S]*?\*\//g, '').replace(/^\s*\/\/.*$/gm, '');
    // `history` literal só aparece na escolha da coleção (tipo + retorno), na manutenção do
    // titular (`historyCol`) e na exclusão (junto da cópia do convidado).
    const literais = repo.match(/'history'/g) ?? [];
    expect(literais.length).toBe(4);
    expect(repo).toMatch(/batch\.delete\(doc\(firestoreDb, 'devices', deviceId, 'history', id\)\);\n\s*batch\.delete\(doc\(firestoreDb, 'devices', deviceId, 'history_guest', id\)\);/);
    expect(repo).toContain("const historyCol = (deviceId: string) => collection(firestoreDb, 'devices', deviceId, 'history');");
  });

  it('WEB-566-08 motivos novos da projeção traduzidos (nunca o código cru)', () => {
    for (const code of ['station_busy', 'telemetry_unavailable', 'soil_sensor_fault', 'soil_already_wet',
      'rain_forecast', 'schedule_skipped', 'demo_pass_expired', 'demo_cooldown', 'demo_quota_exhausted']) {
      const t = translateEventReason(code);
      expect(t).not.toContain('_');
      expect(t.toLowerCase()).not.toBe(code.replace(/_/g, ' '));
    }
  });

  it('WEB-566-09 agenda pulada do convidado é classificada pelo código do motivo', () => {
    const skip = (reason: string, source = 'schedule') =>
      parseActivityLogFromFirestore({ type: 'skipped', source, status: 'skipped', reason, message: 'Agendamento não executado: x', schedule_id: 'abc' }, 'cmd-s');
    expect(classifyAuditEvent(skip('raining_now', 'weather_ai'))).toBe('weather_sensor');
    expect(classifyAuditEvent(skip('rain_forecast', 'weather_ai'))).toBe('weather_forecast');
    expect(classifyAuditEvent(skip('soil_already_wet'))).toBe('wet_soil');
    expect(auditEventResult(skip('soil_already_wet'))).toBe('Agenda bloqueada por umidade na meta ou acima');
    expect(classifyAuditEvent(skip('valve_busy'))).toBe('default');
  });

  it('WEB-566-10 registro da projeção é lido como comando do convidado, sem alerta falso', () => {
    const log = parseActivityLogFromFirestore({
      type: 'command_execution', source: 'manual', status: 'done', result: 'success', reason: 'duration_elapsed',
      message: 'Irrigação concluída por 300 s', command_id: 'demo-1796745000000-cd34',
      details: { requested: { action: 'on', duration: 300 }, final: { action: 'on', duration: 300 } },
      timestamp: new Date(), projection_version: 1,
    }, 'cmd-demo-1796745000000-cd34');
    expect(log.isManualCommand).toBe(true);
    expect(log.isSecurityOrAlert).toBe(false);
    expect(log.isUnregistered).toBe(false);
  });
});
