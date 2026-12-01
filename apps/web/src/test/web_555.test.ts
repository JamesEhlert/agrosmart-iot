/**
 * Testes da 5.55.0: confirmação da válvula com consulta direta ao servidor quando a conexão
 * em tempo real do Firestore congela (celular, 01/12 06:19–06:25Z) e App Check desligado.
 */
import { readFileSync } from 'node:fs';
import { resolve } from 'node:path';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';

type SnapCb = (snap: unknown) => void;
type ErrCb = (err: unknown) => void;
const fs = vi.hoisted(() => ({
  listener: null as null | { next: SnapCb; error: ErrCb },
  serverReads: 0,
  serverDoc: null as null | Record<string, unknown>,
  serverFail: false,
  unsubscribed: 0,
}));

vi.mock('firebase/firestore', async (importOriginal) => {
  const actual = await importOriginal<typeof import('firebase/firestore')>();
  return {
    ...actual,
    doc: () => ({ path: 'devices/D1/commands/C1' }),
    onSnapshot: (_ref: unknown, _opts: unknown, next: SnapCb, error: ErrCb) => {
      fs.listener = { next, error };
      return () => { fs.unsubscribed += 1; };
    },
    getDocFromServer: async () => {
      fs.serverReads += 1;
      if (fs.serverFail) throw new Error('unavailable');
      const d = fs.serverDoc;
      return { exists: () => d !== null, data: () => d ?? undefined };
    },
  };
});

import {
  ACK_SERVER_CHECK_EVERY_MS,
  ACK_SERVER_CHECK_FIRST_MS,
  evaluateCommandAck,
  waitForCommandAck,
} from '../features/irrigation/api/commandApi';
import { APP_CHECK_WEB_ENABLED } from '../shared/config/firebase';

const P = { deviceId: 'D1', commandId: 'C1', targetStatuses: ['started' as const, 'failed' as const, 'error' as const], expectedAction: 'on' as const };
const OFF = { deviceId: 'D1', commandId: 'C1', targetStatuses: ['done' as const, 'failed' as const], expectedAction: 'off' as const };
const snap = (data: Record<string, unknown>, fromCache: boolean) => ({
  exists: () => true, data: () => data, metadata: { fromCache, hasPendingWrites: false },
});
const src = (p: string) => readFileSync(resolve(__dirname, '..', p), 'utf8');

describe('WEB-555 regras de confirmação (puras, iguais para ouvinte e servidor)', () => {
  it('WEB-555-01 confirma "started" de um ON e marca quem confirmou', () => {
    const r = evaluateCommandAck({ command_id: 'C1', device_id: 'D1', last_status: 'started', action: 'on', requested_action: 'on' }, P, 'server_read');
    expect(r.kind).toBe('ack');
    if (r.kind === 'ack') expect(r.event).toMatchObject({ status: 'started', action: 'on', resolvedBy: 'server_read', confirmedByServer: true });
  });
  it('WEB-555-02 espera enquanto o status não é final e recusa documento de outro comando', () => {
    expect(evaluateCommandAck({ command_id: 'C1', last_status: 'pending' }, P).kind).toBe('wait');
    expect(evaluateCommandAck({ command_id: 'OUTRO', last_status: 'started', action: 'on' }, P)).toEqual({ kind: 'mismatch', what: 'identity' });
    expect(evaluateCommandAck({ command_id: 'C1', requested_action: 'off', last_status: 'started' }, P)).toEqual({ kind: 'mismatch', what: 'requested_action' });
  });
  it('WEB-555-03 OFF só vale com "done" + ação off; recusa da estação (rain_interlock) é resposta final', () => {
    expect(evaluateCommandAck({ command_id: 'C1', last_status: 'done', action: 'on' }, OFF).kind).toBe('wait');
    expect(evaluateCommandAck({ command_id: 'C1', last_status: 'done', action: 'off', reason: 'manual_off' }, OFF).kind).toBe('ack');
    const r = evaluateCommandAck({ command_id: 'C1', last_status: 'failed', reason: 'rain_interlock' }, P);
    expect(r.kind === 'ack' && r.event.reason).toBe('rain_interlock');
  });
});

describe('WEB-555 espera do ACK com consulta direta ao servidor', () => {
  beforeEach(() => {
    vi.useFakeTimers();
    Object.assign(fs, { listener: null, serverReads: 0, serverDoc: null, serverFail: false, unsubscribed: 0 });
  });
  afterEach(() => { vi.useRealTimers(); });

  it('WEB-555-04 tempo real congelado (só cache): confirma pela leitura do servidor a partir de 5 s', async () => {
    const p = waitForCommandAck({ ...P, timeoutMs: 20_000 });
    fs.listener!.next(snap({ command_id: 'C1', last_status: 'started', action: 'on' }, true)); // cache: não vale
    fs.serverDoc = { command_id: 'C1', device_id: 'D1', last_status: 'started', action: 'on' };
    await vi.advanceTimersByTimeAsync(ACK_SERVER_CHECK_FIRST_MS - 1);
    expect(fs.serverReads).toBe(0);
    await vi.advanceTimersByTimeAsync(1);
    const ev = await p;
    expect(ev).toMatchObject({ status: 'started', resolvedBy: 'server_read', confirmedByServer: true });
    expect(fs.serverReads).toBe(1);
    expect(fs.unsubscribed).toBe(1);
  });

  it('WEB-555-05 tempo real normal: confirma pelo ouvinte e nem chega a consultar o servidor', async () => {
    const p = waitForCommandAck({ ...P, timeoutMs: 20_000 });
    fs.listener!.next(snap({ command_id: 'C1', last_status: 'started', action: 'on' }, false));
    const ev = await p;
    expect(ev.resolvedBy).toBe('command_doc');
    await vi.advanceTimersByTimeAsync(30_000);
    expect(fs.serverReads).toBe(0);
  });

  it('WEB-555-06 consulta repetida a cada 4 s até o prazo; sem resposta final = "não confirmado"', async () => {
    fs.serverDoc = { command_id: 'C1', last_status: 'dispatching' };
    const p = waitForCommandAck({ ...P, timeoutMs: 20_000 });
    const pegou = p.catch((e: Error) => e.message);
    await vi.advanceTimersByTimeAsync(20_000);
    expect(await pegou).toBe('TIMEOUT_ACK');
    // 5 s, 9 s, 13 s, 17 s
    expect(fs.serverReads).toBe(1 + Math.floor((20_000 - ACK_SERVER_CHECK_FIRST_MS - 1) / ACK_SERVER_CHECK_EVERY_MS));
  });

  it('WEB-555-07 erro de rede no ouvinte não derruba a espera; falha de leitura também não', async () => {
    const p = waitForCommandAck({ ...P, timeoutMs: 20_000 });
    fs.listener!.error(Object.assign(new Error('network'), { code: 'unavailable' }));
    fs.serverFail = true;
    await vi.advanceTimersByTimeAsync(ACK_SERVER_CHECK_FIRST_MS);
    fs.serverFail = false;
    fs.serverDoc = { command_id: 'C1', last_status: 'failed', reason: 'rain_interlock' };
    await vi.advanceTimersByTimeAsync(ACK_SERVER_CHECK_EVERY_MS);
    const ev = await p;
    expect(ev).toMatchObject({ status: 'failed', reason: 'rain_interlock', resolvedBy: 'server_read' });
  });

  it('WEB-555-08 sem permissão (passe revogado) falha na hora, sem esperar 20 s', async () => {
    const p = waitForCommandAck({ ...P, timeoutMs: 20_000 });
    const pegou = p.catch((e: { code?: string }) => e.code);
    fs.listener!.error(Object.assign(new Error('denied'), { code: 'permission-denied' }));
    expect(await pegou).toBe('permission-denied');
    await vi.advanceTimersByTimeAsync(20_000);
    expect(fs.serverReads).toBe(0);
  });
});

describe('WEB-555 App Check desligado (decisão do titular)', () => {
  it('WEB-555-09 o site não liga o App Check nem carrega o reCAPTCHA', () => {
    expect(APP_CHECK_WEB_ENABLED).toBe(false);
    const fb = src('shared/config/firebase.ts');
    const i = fb.indexOf('if (!APP_CHECK_WEB_ENABLED)');
    expect(i).toBeGreaterThan(0);
    expect(fb.indexOf('waitForRecaptchaEnterprise(RECAPTCHA_READY_TIMEOUT_MS)', i)).toBeGreaterThan(i);
  });
  it('WEB-555-10 as páginas não anunciam App Check (seria informação falsa)', () => {
    for (const p of ['pages/AboutProjectPage.tsx', 'features/about/DefenseLayersDiagram.tsx']) {
      const s = src(p).replace(/\/\*[\s\S]*?\*\//g, '');
      expect(s).not.toMatch(/App Check|reCAPTCHA/);
    }
  });
  it('WEB-555-11 versão 5.55.0 ou posterior da série 5.5x', () => {
    expect(JSON.parse(readFileSync(resolve(__dirname, '../../package.json'), 'utf8')).version).toMatch(/^5\.5[5-9]\.\d+$/);
  });
});
