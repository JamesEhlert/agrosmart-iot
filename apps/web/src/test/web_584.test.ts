/**
 * Testes da 5.84.0 (SCH-OVERLAP-01): agendas da mesma estação não podem regar ao mesmo tempo nem
 * "coladas" (intervalo mínimo de 5 min entre o fim de uma rega e o começo da próxima).
 *
 * Por que: o agendador já protege a válvula (pula a segunda rega com `valve_busy`), então o risco
 * real é uma rega sumir em silêncio. A regra pura fica em `model/scheduleOverlap.ts`; o repositório
 * relê as agendas do Firestore e recusa antes de gravar; a tela mostra o conflito ao vivo.
 */
import { readFileSync } from 'node:fs';
import { resolve } from 'node:path';
import { beforeEach, describe, expect, it, vi } from 'vitest';

// ---------- Firestore simulado (só para os testes do repositório) ----------
type Data = Record<string, unknown>;
const fs = vi.hoisted(() => ({
  docs: {} as Record<string, Record<string, unknown>>,
  added: [] as Array<{ path: string; data: unknown }>,
  updated: [] as Array<{ path: string; data: unknown }>,
  txSet: [] as Array<{ path: string; data: unknown }>,
  commits: 0,
  getDocsCalls: 0,
}));

vi.mock('firebase/firestore', async (orig) => {
  const actual = await orig<typeof import('firebase/firestore')>();
  const snap = (path: string) => ({
    id: path.split('/').pop() as string,
    exists: () => path in fs.docs,
    data: () => fs.docs[path],
  });
  return {
    ...actual,
    doc: (_db: unknown, ...parts: string[]) => ({ path: parts.join('/'), id: parts[parts.length - 1] }),
    collection: (_db: unknown, ...parts: string[]) => ({ path: parts.join('/') }),
    getDocs: async (col: { path: string }) => {
      fs.getDocsCalls += 1;
      const prefix = `${col.path}/`;
      const docs = Object.keys(fs.docs)
        .filter((k) => k.startsWith(prefix) && !k.slice(prefix.length).includes('/'))
        .map((k) => snap(k));
      return { docs, size: docs.length, empty: docs.length === 0 };
    },
    getDoc: async (ref: { path: string }) => snap(ref.path),
    addDoc: async (col: { path: string }, data: Data) => {
      const path = `${col.path}/novo-${fs.added.length + 1}`;
      fs.added.push({ path, data });
      fs.docs[path] = data;
      return { id: path.split('/').pop() };
    },
    updateDoc: async (ref: { path: string }, data: Data) => {
      fs.updated.push({ path: ref.path, data });
      fs.docs[ref.path] = { ...(fs.docs[ref.path] ?? {}), ...data };
    },
    deleteField: () => '__apagar__',
    runTransaction: async (_db: unknown, fn: (tx: unknown) => Promise<unknown>) =>
      fn({
        get: async (ref: { path: string }) => snap(ref.path),
        set: (ref: { path: string }, data: Data) => {
          fs.txSet.push({ path: ref.path, data });
          fs.docs[ref.path] = data;
        },
      }),
    writeBatch: () => {
      const ops: Array<{ path: string; data: Data }> = [];
      return {
        update: (ref: { path: string }, data: Data) => ops.push({ path: ref.path, data }),
        commit: async () => {
          fs.commits += 1;
          for (const op of ops) fs.docs[op.path] = { ...(fs.docs[op.path] ?? {}), ...op.data };
        },
      };
    },
  };
});

import { firebaseAuth } from '../shared/config/firebase';
import {
  createDeviceSchedule,
  setDeviceSchedulesEnabled,
  toggleDeviceScheduleEnabled,
  updateDeviceSchedule,
} from '../features/schedules/api/scheduleRepository';
import { ScheduleModel } from '../features/schedules/model/schedule.types';
import { findConflicts } from '../features/schedules/model/scheduleInsights';
import {
  SCHEDULE_MIN_GAP_S,
  ScheduleConflictError,
  checkScheduleSave,
  clashesByDay,
  findBulkEnableClashes,
  findScheduleClashes,
  formatBulkClashMessage,
  formatClashDays,
  formatClashMessage,
  isScheduleConflictError,
  suggestFreeTime,
  windowsClash,
} from '../features/schedules/model/scheduleOverlap';

import { readFirestoreRules } from './repoFiles';

const src = (p: string) => readFileSync(resolve(__dirname, '..', p), 'utf8').replace(/\r\n/g, '\n');

/** Agenda de exemplo: duração em SEGUNDOS (como o site grava desde a 5.78.0). */
function s(id: string, time: string, days: number[], seconds: number, isEnabled = true, extra: Partial<ScheduleModel> = {}): ScheduleModel {
  return { id, label: `Rega ${id}`, time, days, durationMinutes: Math.max(1, Math.ceil(seconds / 60)), durationSeconds: seconds, isEnabled, ...extra };
}
const ids = (list: { otherId: string }[]) => list.map((c) => c.otherId).sort();

describe('SCH-OVERLAP-01 regra pura (intervalo mínimo de 5 min)', () => {
  it('WEB-584-01 o intervalo mínimo é 5 min (300 s)', () => {
    expect(SCHEDULE_MIN_GAP_S).toBe(300);
  });

  it('WEB-584-02 mesmo horário no mesmo dia conflita; em dias diferentes não', () => {
    expect(ids(findScheduleClashes(s('n', '06:00', [1], 60), [s('a', '06:00', [1], 60)]))).toEqual(['a']);
    expect(findScheduleClashes(s('n', '06:00', [2], 60), [s('a', '06:00', [1], 60)])).toEqual([]);
  });

  it('WEB-584-03 começar durante a outra rega conflita (sobreposição clássica)', () => {
    expect(ids(findScheduleClashes(s('n', '06:05', [1], 60), [s('a', '06:00', [1], 600)]))).toEqual(['a']);
  });

  it('WEB-584-04 rega "colada" (06:00 por 10 min e 06:10) conflita: o agendador pularia a segunda', () => {
    expect(ids(findScheduleClashes(s('n', '06:10', [1], 60), [s('a', '06:00', [1], 600)]))).toEqual(['a']);
  });

  it('WEB-584-05 fronteira exata: 06:00 por 10 min → 06:14 conflita, 06:15 pode', () => {
    const a = s('a', '06:00', [1], 600);
    expect(findScheduleClashes(s('n', '06:14', [1], 60), [a])).toHaveLength(1);
    expect(findScheduleClashes(s('n', '06:15', [1], 60), [a])).toEqual([]);
  });

  it('WEB-584-06 rega de 30 s: a próxima pode às 06:06 (06:05 ainda está dentro dos 5 min)', () => {
    const a = s('a', '06:00', [1], 30);
    expect(findScheduleClashes(s('n', '06:05', [1], 30), [a])).toHaveLength(1);
    expect(findScheduleClashes(s('n', '06:06', [1], 30), [a])).toEqual([]);
  });

  it('WEB-584-07 vale nos dois sentidos: a nova antes da existente também precisa terminar 5 min antes', () => {
    const a = s('a', '06:00', [1], 60);
    expect(findScheduleClashes(s('n', '05:50', [1], 300), [a])).toEqual([]); // termina 05:55 + 5 = 06:00: encosta e cabe
    expect(findScheduleClashes(s('n', '05:50', [1], 301), [a])).toHaveLength(1); // 1 s a mais: conflita
    expect(findScheduleClashes(s('n', '05:58', [1], 600), [a])).toHaveLength(1);
  });

  it('WEB-584-08 virada da meia-noite: seg 23:58 por 10 min conflita com ter 00:05; ter 00:13 pode', () => {
    const a = s('a', '23:58', [1], 600);
    expect(ids(findScheduleClashes(s('n', '00:05', [2], 60), [a]))).toEqual(['a']);
    expect(findScheduleClashes(s('n', '00:13', [2], 60), [a])).toEqual([]);
    expect(findScheduleClashes(s('n', '00:05', [3], 60), [a])).toEqual([]); // quarta não
  });

  it('WEB-584-09 virada da semana: dom 23:55 por 15 min conflita com seg 00:10 (e o contrário)', () => {
    const dom = s('dom', '23:55', [7], 900);
    const seg = s('seg', '00:10', [1], 60);
    expect(ids(findScheduleClashes(seg, [dom]))).toEqual(['dom']);
    expect(ids(findScheduleClashes(dom, [seg]))).toEqual(['seg']);
    expect(findScheduleClashes(s('seg', '00:15', [1], 60), [dom])).toEqual([]);
  });

  it('WEB-584-10 agenda pausada nunca conflita (só as ativas contam)', () => {
    expect(findScheduleClashes(s('n', '06:00', [1], 60), [s('a', '06:00', [1], 600, false)])).toEqual([]);
  });

  it('WEB-584-11 edição: a agenda não conflita com ela mesma (mesmo id), mas conflita com as outras', () => {
    const lista = [s('a', '06:00', [1, 2], 600), s('b', '07:00', [1], 60)];
    expect(findScheduleClashes(s('a', '06:00', [1, 2], 600), lista)).toEqual([]);
    expect(ids(findScheduleClashes(s('a', '06:58', [1, 2], 60), lista))).toEqual(['b']);
  });

  it('WEB-584-12 os dias do conflito são os da agenda verificada', () => {
    const c = findScheduleClashes(s('n', '06:05', [1, 2, 3, 4, 5], 60), [s('a', '06:00', [1, 3, 7], 600)]);
    expect(c).toHaveLength(1);
    expect(c[0].days).toEqual([1, 3]);
    expect(clashesByDay(c).get(3)).toEqual(['Rega a']);
    expect(clashesByDay(c).has(2)).toBe(false);
  });

  it('WEB-584-13 agenda antiga só em minutos (sem duration_s) usa minutos × 60', () => {
    const antiga: ScheduleModel = { id: 'old', label: 'Antiga', time: '06:00', days: [1], durationMinutes: 10, isEnabled: true };
    expect(findScheduleClashes(s('n', '06:14', [1], 60), [antiga])).toHaveLength(1);
    expect(findScheduleClashes(s('n', '06:15', [1], 60), [antiga])).toEqual([]);
  });

  it('WEB-584-14 horário inválido ou sem dias não conflita (e não quebra)', () => {
    expect(findScheduleClashes(s('n', '25:00', [1], 60), [s('a', '06:00', [1], 600)])).toEqual([]);
    expect(findScheduleClashes(s('n', '06:00', [], 60), [s('a', '06:00', [1], 600)])).toEqual([]);
    expect(findScheduleClashes(s('n', '06:00', [1], 60), [s('x', 'lixo', [1], 600), s('y', '06:00', [9], 600)])).toEqual([]);
  });

  it('WEB-584-15 confere com uma simulação segundo a segundo da semana (2.000 pares sorteados)', () => {
    // gerador determinístico: o teste é sempre o mesmo
    let seed = 584;
    const rnd = (n: number) => {
      seed = (seed * 1103515245 + 12345) % 2147483648;
      return seed % n;
    };
    const WEEK = 7 * 86400;
    const busy = (start: number, dur: number) => {
      const set = new Set<number>();
      for (let t = 0; t < dur + SCHEDULE_MIN_GAP_S; t += 10) set.add(Math.floor(((start + t) % WEEK) / 10));
      return set;
    };
    for (let i = 0; i < 2000; i += 1) {
      const aStart = rnd(WEEK / 60) * 60; // horários de minuto em minuto
      const bStart = rnd(WEEK / 60) * 60;
      const aDur = (1 + rnd(90)) * 10; // 10..900 s
      const bDur = (1 + rnd(90)) * 10;
      const A = busy(aStart, aDur);
      const B = busy(bStart, bDur);
      const esperado = [...A].some((x) => B.has(x));
      expect(windowsClash(aStart, aDur, bStart, bDur), `${aStart}/${aDur} x ${bStart}/${bDur}`).toBe(esperado);
    }
  });

  it('WEB-584-16 a faixa da lista (findConflicts com intervalo) concorda com a regra do formulário', () => {
    let seed = 17;
    const rnd = (n: number) => {
      seed = (seed * 1103515245 + 12345) % 2147483648;
      return seed % n;
    };
    for (let k = 0; k < 40; k += 1) {
      const lista = Array.from({ length: 8 }, (_, i) =>
        s(`s${i}`, `${String(rnd(24)).padStart(2, '0')}:${String(rnd(60)).padStart(2, '0')}`, [1 + rnd(7), 1 + rnd(7)], (1 + rnd(90)) * 10, rnd(5) !== 0),
      );
      const faixa = findConflicts(lista, SCHEDULE_MIN_GAP_S);
      for (const x of lista.filter((v) => v.isEnabled)) {
        expect((faixa.get(x.id) ?? []).sort()).toEqual(ids(findScheduleClashes(x, lista)));
      }
    }
  });

  it('WEB-584-17 findConflicts sem intervalo continua igual ao de antes (compatível com a 5.78.0)', () => {
    expect(findConflicts([s('a', '06:00', [1], 600), s('b', '06:10', [1], 60)]).size).toBe(0);
    expect(findConflicts([s('a', '06:00', [1], 600), s('b', '06:10', [1], 60)], SCHEDULE_MIN_GAP_S).has('b')).toBe(true);
  });
});

describe('SCH-OVERLAP-01 horário livre, decisão de salvar e "Ativar todas"', () => {
  it('WEB-584-18 sugere o primeiro horário livre para frente (06:15 depois de 06:00 por 10 min)', () => {
    expect(suggestFreeTime(s('n', '06:05', [1], 60), [s('a', '06:00', [1], 600)])).toBe('06:15');
  });

  it('WEB-584-19 sugere o próprio horário quando ele já está livre', () => {
    expect(suggestFreeTime(s('n', '08:00', [1], 60), [s('a', '06:00', [1], 600)])).toBe('08:00');
  });

  it('WEB-584-20 a sugestão vale para TODOS os dias escolhidos e pode passar da meia-noite', () => {
    const lista = [s('a', '23:50', [1], 600), s('b', '00:00', [3], 600)];
    // seg 23:52 conflita com "a"; seguindo em frente: 00:05 bate na "b" de quarta? não (ela é 00:00 na quarta = dia 3)
    const t = suggestFreeTime(s('n', '23:52', [1, 3], 60), lista);
    expect(t).not.toBeNull();
    expect(findScheduleClashes(s('n', t as string, [1, 3], 60), lista)).toEqual([]);
  });

  it('WEB-584-21 dia lotado: sem horário livre devolve null', () => {
    // 72 regas de 15 min a cada 20 min ocupam a segunda inteira (15 + 5 = 20)
    const lotado = Array.from({ length: 72 }, (_, i) => s(`l${i}`, `${String(Math.floor((i * 20) / 60)).padStart(2, '0')}:${String((i * 20) % 60).padStart(2, '0')}`, [1], 900));
    expect(suggestFreeTime(s('n', '06:00', [1], 10), lotado)).toBeNull();
    expect(suggestFreeTime(s('n', '06:00', [2], 10), lotado)).toBe('06:00'); // terça livre... exceto a virada de seg → ter
  });

  it('WEB-584-22 salvar: ATIVA em conflito é recusada com sugestão; PAUSADA passa com o aviso', () => {
    const lista = [s('a', '06:00', [1], 600)];
    const ativa = checkScheduleSave(s('n', '06:05', [1], 60), lista);
    expect(ativa.ok).toBe(false);
    expect(!ativa.ok && ativa.suggestion).toBe('06:15');
    const pausada = checkScheduleSave(s('n', '06:05', [1], 60, false), lista);
    expect(pausada.ok).toBe(true);
    expect(pausada.clashes).toHaveLength(1);
    expect(checkScheduleSave(s('n', '07:00', [1], 60), lista)).toEqual({ ok: true, clashes: [] });
  });

  it('WEB-584-23 "Ativar todas": pares em conflito aparecem uma vez só', () => {
    const lista = [s('a', '06:00', [1], 600, false), s('b', '06:05', [1], 60, false), s('c', '09:00', [1], 60, false)];
    const pares = findBulkEnableClashes(lista, ['a', 'b', 'c']);
    expect(pares).toHaveLength(1);
    expect([pares[0].a.id, pares[0].b.id].sort()).toEqual(['a', 'b']);
  });

  it('WEB-584-24 "Ativar todas": conflito antigo entre agendas JÁ ativas não impede ativar outra que cabe', () => {
    const lista = [s('a', '06:00', [1], 600), s('b', '06:05', [1], 60), s('c', '09:00', [1], 60, false)];
    expect(findBulkEnableClashes(lista, ['c'])).toEqual([]);
    expect(findBulkEnableClashes([...lista, s('d', '06:20', [1], 60, false)], ['d'])).toEqual([]);
    expect(findBulkEnableClashes([...lista, s('e', '06:12', [1], 60, false)], ['e'])).toHaveLength(1);
  });

  it('WEB-584-25 frases: nome entre aspas, horário, dias, 5 min; dono do ponto de vista de quem salva', () => {
    const c = findScheduleClashes(s('n', '06:05', [1, 3], 60), [s('a', '06:00', [1, 3], 600)]);
    const msg = formatClashMessage(c);
    expect(msg).toContain('“Rega a” às 06:00 (seg, qua)');
    expect(msg).toContain('pelo menos 5 min');
    expect(formatClashMessage(c, true)).toContain('(do administrador)');
    const deConvidado = findScheduleClashes(s('n', '06:05', [1], 60), [s('t', '06:00', [1], 300, true, { createdByDemo: true })]);
    expect(formatClashMessage(deConvidado, false)).toContain('(Usuário Teste)');
    expect(formatClashMessage(deConvidado, true)).not.toContain('administrador');
    expect(formatClashDays([1, 2, 3, 4, 5, 6, 7])).toBe('todos os dias');
    const muitos = findScheduleClashes(s('n', '06:00', [1, 2, 3, 4, 5], 900), [1, 2, 3, 4, 5].map((d) => s(`x${d}`, '06:00', [d], 60)));
    expect(formatClashMessage(muitos)).toContain('e mais 2');
    expect(formatBulkClashMessage([{ a: { id: 'a', label: 'A' }, b: { id: 'b', label: 'B' } }])).toContain('Nenhuma rotina foi ativada');
  });
});

// ---------- Repositório: relê o Firestore e recusa antes de gravar ----------
const DEV = 'estacao-teste';
const path = (id: string) => `devices/${DEV}/schedules/${id}`;

function asUser(isDemo: boolean, demoSid = 'sessao-584'): void {
  Object.defineProperty(firebaseAuth, 'currentUser', {
    get: () => ({
      uid: isDemo ? 'convidado' : 'titular',
      getIdTokenResult: async () => ({ claims: isDemo ? { is_demo: true, demo_sid: demoSid } : {} }),
    }),
    configurable: true,
  });
}

/** Documento como o Firestore guarda (snake_case). */
function stored(label: string, time: string, days: number[], seconds: number, enabled = true, extra: Data = {}): Data {
  return { label, time, days, duration_minutes: Math.ceil(seconds / 60), duration_s: seconds, enabled, ...extra };
}

describe('SCH-OVERLAP-01 repositório (Firestore simulado)', () => {
  beforeEach(() => {
    fs.docs = {};
    fs.added = [];
    fs.updated = [];
    fs.txSet = [];
    fs.commits = 0;
    fs.getDocsCalls = 0;
    fs.docs[path('manha')] = stored('Rega da manhã', '06:00', [1, 3, 5], 600);
    asUser(false);
  });

  it('WEB-584-26 titular: criar ATIVA em conflito é recusado antes de gravar (com horário livre)', async () => {
    const p = createDeviceSchedule(DEV, { label: 'Nova', time: '06:10', days: [3], durationSeconds: 60, isEnabled: true });
    await expect(p).rejects.toBeInstanceOf(ScheduleConflictError);
    await p.catch((e: ScheduleConflictError) => {
      expect(e.message).toContain('“Rega da manhã”');
      expect(e.suggestion).toBe('06:15');
      expect(e.clashes[0].days).toEqual([3]);
    });
    expect(fs.added).toEqual([]);
  });

  it('WEB-584-27 titular: criar PAUSADA em conflito grava; criar ativa em horário livre grava', async () => {
    await createDeviceSchedule(DEV, { label: 'Pausada', time: '06:10', days: [3], durationSeconds: 60, isEnabled: false });
    await createDeviceSchedule(DEV, { label: 'Livre', time: '06:15', days: [1, 3, 5], durationSeconds: 60, isEnabled: true });
    expect(fs.added.map((a) => (a.data as Data).label)).toEqual(['Pausada', 'Livre']);
  });

  it('WEB-584-28 titular: editar a própria agenda sem mudar nada passa; editar para cima de outra é recusado', async () => {
    fs.docs[path('tarde')] = stored('Rega da tarde', '17:00', [1], 300);
    await updateDeviceSchedule(DEV, 'manha', { label: 'Rega da manhã (novo nome)', time: '06:00', days: [1, 3, 5], durationSeconds: 600, isEnabled: true });
    expect(fs.updated).toHaveLength(1);
    await expect(
      updateDeviceSchedule(DEV, 'tarde', { label: 'Rega da tarde', time: '06:12', days: [1], durationSeconds: 300, isEnabled: true }),
    ).rejects.toSatisfy(isScheduleConflictError);
    expect(fs.updated).toHaveLength(1);
  });

  it('WEB-584-29 aumentar a duração também é conferido (06:00 de 10 → 15 min passa a bater na das 06:19)', async () => {
    fs.docs[path('b')] = stored('B', '06:19', [1], 60);
    // com 10 min (fim 06:10 + 5 = 06:15) cabia; com 15 min (fim 06:15 + 5 = 06:20) não cabe mais
    await expect(
      updateDeviceSchedule(DEV, 'manha', { label: 'Rega da manhã', time: '06:00', days: [1, 3, 5], durationSeconds: 900, isEnabled: true }),
    ).rejects.toSatisfy(isScheduleConflictError);
  });

  it('WEB-584-30 convidado: não cruza com a agenda do administrador (nem chega a reservar vaga)', async () => {
    asUser(true);
    const p = createDeviceSchedule(DEV, { label: 'Teste do recrutador', time: '06:05', days: [1], durationSeconds: 60, isEnabled: true });
    await expect(p).rejects.toSatisfy(isScheduleConflictError);
    await p.catch((e: Error) => expect(e.message).toContain('(do administrador)'));
    expect(fs.txSet).toEqual([]);
  });

  it('WEB-584-31 convidado: em horário livre cria na vaga da sessão, como antes', async () => {
    asUser(true);
    const id = await createDeviceSchedule(DEV, { label: 'Teste livre', time: '10:00', days: [1], durationSeconds: 60, isEnabled: true });
    expect(id).toBe('demo-sessao-584-0');
    expect(fs.txSet).toHaveLength(1);
    expect(fs.getDocsCalls).toBe(1);
  });

  it('WEB-584-32 ativar pelo card: em conflito é recusado; pausar nunca é conferido', async () => {
    fs.docs[path('p')] = stored('Pausada', '06:05', [5], 60, false);
    await expect(toggleDeviceScheduleEnabled(DEV, 'p', true)).rejects.toThrow(/Não dá para ativar “Pausada”/);
    expect(fs.updated).toEqual([]);
    await toggleDeviceScheduleEnabled(DEV, 'manha', false);
    expect(fs.updated).toEqual([{ path: path('manha'), data: { enabled: false } }]);
    expect(fs.getDocsCalls).toBe(1); // só a tentativa de ativar leu a lista
  });

  it('WEB-584-33 "Ativar todas": tudo ou nada', async () => {
    fs.docs[path('p1')] = stored('P1', '06:05', [1], 60, false);
    fs.docs[path('p2')] = stored('P2', '09:00', [1], 60, false);
    await expect(setDeviceSchedulesEnabled(DEV, ['p1', 'p2'], true)).rejects.toThrow(/Nenhuma rotina foi ativada/);
    expect(fs.commits).toBe(0);
    expect(await setDeviceSchedulesEnabled(DEV, ['p2'], true)).toBe(1);
    expect(fs.commits).toBe(1);
    expect(await setDeviceSchedulesEnabled(DEV, ['manha', 'p2'], false)).toBe(2); // pausar: sem conferência
  });
});

describe('SCH-OVERLAP-01 telas', () => {
  it('WEB-584-34 lista usa o intervalo mínimo, passa as agendas ao formulário e trata o erro de conflito', () => {
    const lista = src('features/schedules/components/ScheduleList.tsx');
    expect(lista).toContain('findConflicts(schedules, SCHEDULE_MIN_GAP_S)');
    expect(lista).toContain('schedules={schedules}');
    expect(lista).toContain('data-testid="schedule-resolve"');
    expect((lista.match(/isScheduleConflictError\(err\)/g) ?? []).length).toBe(2);
  });

  it('WEB-584-35 formulário: conflito ao vivo, "Usar HH:MM", bloqueio só de agenda ativa e cópia no horário livre', () => {
    const form = src('features/schedules/components/ScheduleFormModal.tsx');
    expect(form).toContain('data-testid="schedule-clash"');
    expect(form).toContain('data-testid="schedule-use-free-time"');
    expect(form).toContain('const blockedByClash = isEnabled && liveClashes.length > 0;');
    expect(form).toMatch(/time: free \?\? prefill\.time/);
    // a lista em tempo real não reinicia o rascunho (só a abertura reinicia)
    expect(form).toMatch(/\}, \[isOpen, scheduleToEdit, prefill, deviceId, maxSeconds\]\);/);
  });

  it('WEB-584-36 regras do Firestore sem mudança: o limite (não comparam agendas) fica documentado no repositório', () => {
    const repo = src('features/schedules/api/scheduleRepository.ts');
    expect(repo).toContain('SCH-OVERLAP-SRV-01');
    const regras = readFirestoreRules();
    // web 5.85.0 (WEB-WATER-01) subiu as regras para v5.37.0 só para LER o `water_daily`; o bloco das
    // agendas continua o mesmo da v5.36.0 (nenhuma comparação entre agendas).
    expect(regras).toMatch(/\/\/ VERSAO: v5\.3[67]\.0/);
    expect(regras).not.toMatch(/overlap|sobrepos/i);
  });
});
