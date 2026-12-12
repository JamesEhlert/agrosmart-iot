/**
 * Testes da 5.56.2: confirmação da válvula também pela leitura da estação na API da AWS
 * (caso de 03/12: o tempo real do Firestore não chegava ao navegador do convidado, mas a
 * API da AWS funcionava — os comandos dele saíam e a estação executava).
 */
import { readFileSync } from 'node:fs';
import { resolve } from 'node:path';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';

const fs = vi.hoisted(() => ({
  listener: null as null | { next: (s: unknown) => void; error: (e: unknown) => void },
  serverReads: 0,
}));
vi.mock('firebase/firestore', async (orig) => {
  const actual = await orig<typeof import('firebase/firestore')>();
  return {
    ...actual,
    doc: () => ({ path: 'devices/D1/commands/C1' }),
    onSnapshot: (_r: unknown, _o: unknown, next: (s: unknown) => void, error: (e: unknown) => void) => { fs.listener = { next, error }; return () => undefined; },
    // canal em tempo real mudo: a leitura "do servidor" (que usa o mesmo canal) nunca responde
    getDocFromServer: () => { fs.serverReads += 1; return new Promise(() => undefined); },
  };
});

import { ACK_TELEMETRY_EVERY_MS, ACK_TELEMETRY_FIRST_MS, telemetryAckEvent, telemetryConfirms, waitForCommandAck } from '../features/irrigation/api/commandApi';
import { parseValveReading } from '../features/telemetry/api/telemetryApi';

const src = (p: string) => readFileSync(resolve(__dirname, '..', p), 'utf8');
// web 5.81.1: a leitura precisa ter horário da placa depois do comando; por padrão, "agora".
const R = (valveState: number | null, seq: number | null, deviceTs: number = Math.floor(Date.now() / 1000)) => ({ valveState, seq, deviceTs });

describe('WEB-5562 leitura da válvula pela API da AWS', () => {
  it('WEB-5562-01 lê valve_state de sys (ou da raiz), seq e horário; resposta vazia = null', () => {
    expect(parseValveReading({ data: [{ telemetry_seq: 229111, timestamp: 1796098111, sys: { valve_state: 1 } }] })).toEqual({ valveState: 1, seq: 229111, deviceTs: 1796098111 });
    expect(parseValveReading({ data: [{ telemetry_seq: '7', timestamp: '9', valve_state: '0' }] })).toEqual({ valveState: 0, seq: 7, deviceTs: 9 });
    expect(parseValveReading({ data: [] })).toBeNull();
    expect(parseValveReading({ data: [{ sys: {} }] })).toEqual({ valveState: null, seq: null, deviceTs: null });
  });

  it('WEB-5562-02 regra (web 5.81.1): estado pedido + leitura NOVA (seq maior) + tirada depois do comando', () => {
    const N = 1_797_044_233; // início da espera (já com a folga do relógio)
    expect(telemetryConfirms('on', R(0, 10, N), R(1, 11, N), N)).toBe(true);
    expect(telemetryConfirms('on', R(0, 10, N), R(0, 11, N), N)).toBe(false); // recusada (ex.: chuva)
    expect(telemetryConfirms('on', R(1, 10, N), R(1, 10, N), N)).toBe(false); // mesma leitura: não prova nada
    expect(telemetryConfirms('off', R(1, 10, N), R(1, 10, N), N)).toBe(false);
    expect(telemetryConfirms('off', R(1, 10, N), R(0, 12, N), N)).toBe(true);
    expect(telemetryConfirms('off', R(0, 10, N), R(0, 10, N), N)).toBe(false); // antes: "já estava desligada" (incidente 12/12)
    expect(telemetryConfirms('off', R(1, 10, N), R(0, 12, N - 1), N)).toBe(false); // tirada antes do comando
    expect(telemetryConfirms('off', R(1, 10, N), R(0, 9, N), N)).toBe(false); // seq menor (fila do cartão)
    expect(telemetryConfirms('off', R(1, 10, N), R(0, 12, N), null)).toBe(false); // sem marco de tempo: nunca confirma
    expect(telemetryConfirms('config', R(0, 1, N), R(1, 2, N), N)).toBe(false);
    expect(telemetryConfirms('on', null, R(null, 2, N), N)).toBe(false);
  });

  it('WEB-5562-03 evento montado: ON = started, OFF = done, sempre marcado como "telemetry"', () => {
    expect(telemetryAckEvent('C1', 'on')).toMatchObject({ status: 'started', result: 'success', action: 'on', resolvedBy: 'telemetry', reason: 'telemetry_confirmed' });
    expect(telemetryAckEvent('C1', 'off')).toMatchObject({ status: 'done', result: 'success', action: 'off', resolvedBy: 'telemetry' });
  });
});

describe('WEB-5562 espera do ACK com tempo real mudo (cenário do convidado em 03/12)', () => {
  beforeEach(() => { vi.useFakeTimers(); fs.listener = null; fs.serverReads = 0; });
  afterEach(() => { vi.useRealTimers(); });

  it('WEB-5562-04 ON: só cache no Firestore, leitura do servidor travada -> confirma pela AWS em ~3 s', async () => {
    const leituras = [R(0, 10), R(1, 11)];
    const readValve = vi.fn(async () => leituras.shift() ?? R(1, 11));
    const p = waitForCommandAck({ deviceId: 'D1', commandId: 'C1', expectedAction: 'on', targetStatuses: ['started', 'failed'], timeoutMs: 20_000, readValve });
    fs.listener!.next({ exists: () => true, data: () => ({ command_id: 'C1', last_status: 'pending' }), metadata: { fromCache: true, hasPendingWrites: false } });
    await vi.advanceTimersByTimeAsync(ACK_TELEMETRY_FIRST_MS);
    const ev = await p;
    expect(ev).toMatchObject({ status: 'started', action: 'on', resolvedBy: 'telemetry' });
    expect(readValve).toHaveBeenCalledTimes(2); // linha de base + 1 leitura
  });

  it('WEB-5562-05 (web 5.81.1) OFF com a leitura de sempre (0, mesmo seq): NÃO confirma; prazo esgota', async () => {
    const readValve = vi.fn(async () => R(0, 50));
    const p = waitForCommandAck({ deviceId: 'D1', commandId: 'C1', expectedAction: 'off', targetStatuses: ['done', 'failed'], timeoutMs: 20_000, readValve });
    const erro = p.catch((e: Error) => e.message);
    await vi.advanceTimersByTimeAsync(20_000);
    expect(await erro).toBe('TIMEOUT_ACK'); // "já estava desligada" só pelo ACK already_off da estação
  });

  it('WEB-5562-06 recusa da estação (válvula continua 0): não inventa sucesso; prazo esgota', async () => {
    const readValve = vi.fn(async () => R(0, 10));
    const p = waitForCommandAck({ deviceId: 'D1', commandId: 'C1', expectedAction: 'on', targetStatuses: ['started', 'failed'], timeoutMs: 20_000, readValve });
    const erro = p.catch((e: Error) => e.message);
    await vi.advanceTimersByTimeAsync(20_000);
    expect(await erro).toBe('TIMEOUT_ACK');
    expect(readValve.mock.calls.length).toBe(2 + Math.floor((20_000 - ACK_TELEMETRY_FIRST_MS - 1) / ACK_TELEMETRY_EVERY_MS));
  });

  it('WEB-5562-07 tempo real normal: o Firestore confirma primeiro e a reserva nem é usada', async () => {
    const readValve = vi.fn(async () => R(0, 10));
    const p = waitForCommandAck({ deviceId: 'D1', commandId: 'C1', expectedAction: 'on', targetStatuses: ['started', 'failed'], timeoutMs: 20_000, readValve });
    fs.listener!.next({ exists: () => true, data: () => ({ command_id: 'C1', last_status: 'started', action: 'on' }), metadata: { fromCache: false, hasPendingWrites: false } });
    expect((await p).resolvedBy).toBe('command_doc');
    await vi.advanceTimersByTimeAsync(20_000);
    expect(readValve).toHaveBeenCalledTimes(1); // só a linha de base
  });

  it('WEB-5562-10 base lenta: nada é confirmado antes de a leitura de base chegar', async () => {
    let liberaBase: (v: unknown) => void = () => undefined;
    const readValve = vi.fn()
      .mockImplementationOnce(() => new Promise((res) => { liberaBase = res; }))
      .mockImplementation(async () => R(1, 10));
    const p = waitForCommandAck({ deviceId: 'D1', commandId: 'C1', expectedAction: 'on', targetStatuses: ['started', 'failed'], timeoutMs: 20_000, readValve });
    let resolvido = false; void p.then(() => { resolvido = true; });
    await vi.advanceTimersByTimeAsync(ACK_TELEMETRY_FIRST_MS + 1000);
    expect(resolvido).toBe(false);
    expect(readValve).toHaveBeenCalledTimes(1);
    liberaBase(R(0, 9));
    await vi.advanceTimersByTimeAsync(10);
    expect((await p).resolvedBy).toBe('telemetry'); // base 0 -> leitura nova 1
  });

  it('WEB-5562-11 base falhou: a primeira leitura vira a base e só uma leitura seguinte, nova, confirma', async () => {
    const readValve = vi.fn()
      .mockImplementationOnce(async () => { throw new Error('rede'); })
      .mockImplementationOnce(async () => R(0, 10))
      .mockImplementation(async () => R(1, 11));
    const p = waitForCommandAck({ deviceId: 'D1', commandId: 'C1', expectedAction: 'on', targetStatuses: ['started', 'failed'], timeoutMs: 20_000, readValve });
    await vi.advanceTimersByTimeAsync(ACK_TELEMETRY_FIRST_MS);
    expect(readValve).toHaveBeenCalledTimes(2);
    await vi.advanceTimersByTimeAsync(ACK_TELEMETRY_EVERY_MS);
    expect((await p).resolvedBy).toBe('telemetry');
  });

  it('WEB-5562-08 a tela usa a reserva nos dois sentidos e avisa quando o tempo real falhou', () => {
    const hook = src('features/irrigation/hooks/useValveControl.ts');
    expect(hook.match(/readValve: \(\) => fetchLatestValveReading\(targetDeviceId, controller\.signal\)/g)?.length).toBe(2);
    expect(hook).toContain("const byTelemetry = ack.resolvedBy === 'telemetry';");
    expect(hook).toContain('SLOW_REALTIME_NOTE');
  });

  it('WEB-5562-09 versão 5.56.2 ou posterior da série 5.5x', () => {
    expect(JSON.parse(readFileSync(resolve(__dirname, '../../package.json'), 'utf8')).version).toMatch(/^5\.(5[6-9]|[6-9]\d)\.\d+$/);
  });
});
