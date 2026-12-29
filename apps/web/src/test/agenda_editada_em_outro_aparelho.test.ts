/**
 * Web v5.90.0 — WEB-EDIT-CONC-01: a mesma agenda editada em dois aparelhos.
 * Regra pura de comparação e o repositório de verdade gravando num Firestore de mentira com
 * transação: o teste muda o documento "por fora" depois que a janela abriu.
 */
import { beforeEach, describe, expect, it, vi } from 'vitest';
import type { ScheduleModel } from '../features/schedules/model/schedule.types';
import {
  ScheduleChangedElsewhereError,
  formatDriftFields,
  isScheduleChangedElsewhereError,
  scheduleDrift,
} from '../features/schedules/model/scheduleConcurrency';

const db = vi.hoisted(() => ({
  docs: new Map<string, Record<string, unknown>>(),
  updates: [] as Array<{ path: string; data: Record<string, unknown>; inTransaction: boolean }>,
  /** Roda uma vez, logo depois da leitura dentro da transação (simula o outro aparelho). */
  afterTxRead: null as null | (() => void),
  txRuns: 0,
}));

vi.mock('firebase/firestore', () => {
  type Ref = { path: string };
  const snap = (path: string) => {
    const data = db.docs.get(path);
    return { exists: () => data !== undefined, data: () => data, id: path.split('/').pop() };
  };
  const apply = (ref: Ref, data: Record<string, unknown>, inTransaction: boolean) => {
    if (!db.docs.has(ref.path)) throw Object.assign(new Error('not-found'), { code: 'not-found' });
    db.docs.set(ref.path, { ...db.docs.get(ref.path), ...data });
    db.updates.push({ path: ref.path, data, inTransaction });
  };
  return {
    collection: (_db: unknown, ...parts: string[]) => ({ path: parts.join('/') }),
    doc: (_db: unknown, ...parts: string[]) => ({ path: parts.join('/') }),
    getDoc: async (ref: Ref) => snap(ref.path),
    getDocs: async (col: Ref) => ({
      docs: [...db.docs.keys()]
        .filter((p) => p.startsWith(`${col.path}/`))
        .map((p) => ({ id: p.split('/').pop(), data: () => db.docs.get(p) })),
    }),
    updateDoc: async (ref: Ref, data: Record<string, unknown>) => apply(ref, data, false),
    runTransaction: async (_db: unknown, fn: (tx: unknown) => Promise<unknown>) => {
      db.txRuns += 1;
      return fn({
        get: async (ref: Ref) => {
          const s = snap(ref.path);
          const hook = db.afterTxRead;
          db.afterTxRead = null;
          hook?.();
          return s;
        },
        update: (ref: Ref, data: Record<string, unknown>) => apply(ref, data, true),
      });
    },
    deleteField: () => '__delete__',
    addDoc: vi.fn(), deleteDoc: vi.fn(), onSnapshot: vi.fn(), writeBatch: vi.fn(),
  };
});
vi.mock('../shared/config/firebase', () => ({
  firebaseAuth: { currentUser: { getIdTokenResult: async () => ({ claims: {} }) } },
}));
vi.mock('../shared/config/firestore', () => ({ firestoreDb: {} }));

import { updateDeviceSchedule } from '../features/schedules/api/scheduleRepository';

const DEVICE = 'estacao-exemplo-01';
const PATH = `devices/${DEVICE}/schedules/a1`;

const base: ScheduleModel = {
  id: 'a1', label: 'Rega da manhã', time: '06:30', days: [1, 2, 3, 4, 5], durationMinutes: 10, isEnabled: true,
};
const stored = () => ({ label: 'Rega da manhã', time: '06:30', days: [1, 2, 3, 4, 5], duration_minutes: 10, enabled: true });
const myEdit = { label: 'Rega da manhã', time: '07:00', days: [1, 2, 3, 4, 5], durationSeconds: 600, isEnabled: true };

beforeEach(() => {
  db.docs.clear();
  db.docs.set(PATH, stored());
  db.updates.length = 0;
  db.afterTxRead = null;
  db.txRuns = 0;
});

describe('WEB-EDIT-CONC-01: comparação da agenda aberta com a agenda de agora', () => {
  it('agenda igual não acusa nada (ordem dos dias, espaços no nome e minutos × segundos não contam)', () => {
    expect(scheduleDrift(base, { ...base })).toEqual([]);
    expect(scheduleDrift(base, { ...base, days: [5, 4, 3, 2, 1] })).toEqual([]);
    expect(scheduleDrift(base, { ...base, label: ' Rega da manhã ' })).toEqual([]);
    expect(scheduleDrift(base, { ...base, durationMinutes: 10, durationSeconds: 600 })).toEqual([]);
  });

  it('cada campo que a pessoa edita é acusado pelo nome', () => {
    expect(scheduleDrift(base, { ...base, label: 'Outro nome' })).toEqual(['label']);
    expect(scheduleDrift(base, { ...base, time: '06:31' })).toEqual(['time']);
    expect(scheduleDrift(base, { ...base, days: [1, 2, 3] })).toEqual(['days']);
    expect(scheduleDrift(base, { ...base, durationSeconds: 590 })).toEqual(['duration']);
    expect(scheduleDrift(base, { ...base, isEnabled: false })).toEqual(['enabled']);
    expect(scheduleDrift(base, { ...base, time: '09:00', isEnabled: false })).toEqual(['time', 'enabled']);
  });

  it('a frase junta os campos em português', () => {
    expect(formatDriftFields(['time'])).toBe('o horário');
    expect(formatDriftFields(['time', 'days'])).toBe('o horário e os dias');
    expect(formatDriftFields(['label', 'time', 'duration'])).toBe('o nome, o horário e a duração');
  });
});

describe('WEB-EDIT-CONC-01: o repositório gravando', () => {
  it('ninguém mexeu: grava dentro da transação', async () => {
    await updateDeviceSchedule(DEVICE, 'a1', myEdit, base);
    expect(db.updates).toHaveLength(1);
    expect(db.updates[0]).toMatchObject({ path: PATH, inTransaction: true, data: { time: '07:00' } });
  });

  it('outro aparelho mudou o horário depois que a janela abriu: nada é gravado e o erro diz o que mudou', async () => {
    db.docs.set(PATH, { ...stored(), time: '18:00' });
    const err = await updateDeviceSchedule(DEVICE, 'a1', myEdit, base).catch((e: unknown) => e);
    expect(isScheduleChangedElsewhereError(err)).toBe(true);
    const e = err as ScheduleChangedElsewhereError;
    expect(e.kind).toBe('changed');
    expect(e.changed).toEqual(['time']);
    expect(e.current?.time).toBe('18:00');
    expect(e.message).toContain('mudou o horário');
    expect(e.message).toContain('Nada foi gravado');
    expect(db.updates).toEqual([]);
    expect(db.docs.get(PATH)?.time).toBe('18:00');
  });

  it('a mudança chega ENTRE a conferência de conflito e a gravação: a transação ainda pega', async () => {
    db.afterTxRead = null;
    // o documento muda depois da leitura da lista (conflitos) e antes da leitura da transação
    const original = db.docs.get(PATH);
    let listRead = false;
    const realGet = db.docs.get.bind(db.docs);
    db.docs.get = ((key: string) => {
      const value = realGet(key);
      if (key === PATH && !listRead) { listRead = true; db.docs.set(PATH, { ...original, enabled: false }); }
      return value;
    }) as typeof db.docs.get;
    const err = await updateDeviceSchedule(DEVICE, 'a1', myEdit, base).catch((e: unknown) => e);
    db.docs.get = realGet;
    expect(isScheduleChangedElsewhereError(err)).toBe(true);
    expect((err as ScheduleChangedElsewhereError).changed).toEqual(['enabled']);
    expect(db.updates).toEqual([]);
  });

  it('outro aparelho excluiu a agenda: nada é gravado e o erro diz que foi excluída', async () => {
    db.docs.delete(PATH);
    const err = await updateDeviceSchedule(DEVICE, 'a1', myEdit, base).catch((e: unknown) => e);
    expect(isScheduleChangedElsewhereError(err)).toBe(true);
    expect((err as ScheduleChangedElsewhereError).kind).toBe('deleted');
    expect((err as ScheduleChangedElsewhereError).message).toContain('excluída em outro aparelho');
    expect(db.updates).toEqual([]);
  });

  it('salvar de novo com a versão vista no aviso grava por cima (decisão informada)', async () => {
    db.docs.set(PATH, { ...stored(), time: '18:00' });
    const first = (await updateDeviceSchedule(DEVICE, 'a1', myEdit, base).catch((e: unknown) => e)) as ScheduleChangedElsewhereError;
    await updateDeviceSchedule(DEVICE, 'a1', myEdit, first.current ?? undefined);
    expect(db.updates).toHaveLength(1);
    expect(db.docs.get(PATH)?.time).toBe('07:00');
  });

  it('chamada antiga, sem a agenda de base, grava direto como antes', async () => {
    db.docs.set(PATH, { ...stored(), time: '18:00' });
    await updateDeviceSchedule(DEVICE, 'a1', myEdit);
    expect(db.txRuns).toBe(0);
    expect(db.updates).toHaveLength(1);
    expect(db.updates[0].inTransaction).toBe(false);
  });
});
