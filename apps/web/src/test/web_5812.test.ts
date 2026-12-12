/**
 * web 5.81.2 — WEB-LATE-ACK-01: confirmação real que chega DEPOIS do prazo de 20 s.
 *
 * TB-38 de 12/12/2026 (fw 5.33.0, sessão MQTT persistente): o titular clicou em DESLIGAR às
 * 06:03:44.222Z com o roteador fora (app-1797055424222-542182). O site esperou 20 s e mostrou
 * "Estado não confirmado" (correto). A AWS guardou o OFF, a estação reconectou às 06:04:38Z,
 * desligou às 06:04:44Z e a confirmação foi gravada às 06:04:45Z — mas a tela continuou laranja
 * até o titular clicar de novo às 06:06:41Z, porque o site tinha parado de escutar o comando.
 */
import { readFileSync } from 'node:fs';
import { resolve } from 'node:path';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';

let docStatus: Record<string, unknown> = { command_id: 'C1', device_id: 'D1', last_status: 'pending', requested_action: 'off' };
const listeners: Array<(s: unknown) => void> = [];
const snap = () => ({ exists: () => true, data: () => ({ ...docStatus }), metadata: { fromCache: false, hasPendingWrites: false } });

vi.mock('firebase/firestore', async (orig) => {
  const actual = await orig<typeof import('firebase/firestore')>();
  return {
    ...actual,
    doc: () => ({ path: 'devices/D1/commands/C1' }),
    onSnapshot: (_r: unknown, _o: unknown, next: (s: unknown) => void) => {
      listeners.push(next);
      next(snap());
      return () => { const i = listeners.indexOf(next); if (i >= 0) listeners.splice(i, 1); };
    },
    getDocFromServer: async () => snap(),
  };
});

import {
  LATE_ACK_SERVER_CHECK_MS,
  LATE_ACK_WATCH_MS,
  waitForCommandAck,
} from '../features/irrigation/api/commandApi';
import { resolveLateAck } from '../features/irrigation/hooks/useValveControl';
import { resolveValveStatusLine } from '../features/irrigation/components/valveControlView';
import type { CommandAckEvent } from '../features/irrigation/model/command.types';
import { parseTelemetryItem } from '../features/telemetry/model/telemetry.schema';

const src = (p: string) => readFileSync(resolve(__dirname, '..', p), 'utf8');
const fmt = () => '03:04:45';
const ack = (over: Partial<CommandAckEvent>): CommandAckEvent => ({
  commandId: 'C1', status: 'done', result: 'success', action: 'off', duration: null, reason: 'manual_off',
  error: null, updatedAt: new Date('2026-12-12T06:04:45.000Z'), evidence: 'controller_report',
  terminalEventId: 'b26199f9433338f29cec3aacaa43d912', ackProtocol: null, interruptedCommandId: null,
  resolvedBy: 'command_doc', confirmedByServer: true, ...over,
});

describe('web 5.81.2 — escuta depois do prazo (WEB-LATE-ACK-01)', () => {
  beforeEach(() => {
    vi.useFakeTimers();
    vi.setSystemTime(new Date('2026-12-12T06:04:04.682Z'));
    docStatus = { command_id: 'C1', device_id: 'D1', last_status: 'pending', requested_action: 'off' };
    listeners.length = 0;
  });
  afterEach(() => { vi.useRealTimers(); });

  it('WEB-5812-01 replay do TB-38: a confirmação real 41 s depois resolve a escuta tardia', async () => {
    const p = waitForCommandAck({
      deviceId: 'D1', commandId: 'C1', expectedAction: 'off', targetStatuses: ['done', 'failed', 'error', 'publish_failed'],
      timeoutMs: LATE_ACK_WATCH_MS, serverCheckFirstMs: LATE_ACK_SERVER_CHECK_MS, serverCheckEveryMs: LATE_ACK_SERVER_CHECK_MS,
      logScope: 'ack.late',
    });
    await vi.advanceTimersByTimeAsync(40_000);
    docStatus = { ...docStatus, last_status: 'done', result: 'success', action: 'off', reason: 'manual_off', evidence: 'controller_report' };
    listeners.forEach((l) => l(snap()));
    await expect(p).resolves.toMatchObject({ status: 'done', result: 'success', reason: 'manual_off' });
  });

  it('WEB-5812-02 sem resposta, a escuta tardia termina em 65 min (não fica para sempre)', async () => {
    const p = waitForCommandAck({
      deviceId: 'D1', commandId: 'C1', expectedAction: 'off', targetStatuses: ['done', 'failed'],
      timeoutMs: LATE_ACK_WATCH_MS, serverCheckFirstMs: LATE_ACK_SERVER_CHECK_MS, serverCheckEveryMs: LATE_ACK_SERVER_CHECK_MS,
      logScope: 'ack.late',
    });
    const erro = p.catch((e: Error) => e.message);
    await vi.advanceTimersByTimeAsync(LATE_ACK_WATCH_MS);
    expect(await erro).toBe('TIMEOUT_ACK');
    expect(LATE_ACK_WATCH_MS).toBeGreaterThanOrEqual(60 * 60_000);
  });

  it('WEB-5812-03 a escuta tardia nunca confirma por cache nem por leitura da AWS', () => {
    const api = src('features/irrigation/api/commandApi.ts');
    const hook = src('features/irrigation/hooks/useValveControl.ts');
    expect(api).toContain("if (snap.metadata.fromCache || snap.metadata.hasPendingWrites) { cacheSnapshots += 1; return; }");
    const late = hook.slice(hook.indexOf('const startLateAckWatch'), hook.indexOf('const deviceValveOpen'));
    expect(late).toContain("logScope: 'ack.late'");
    expect(late).not.toContain('readValve');
  });

  it('WEB-5812-04 OFF confirmado tarde: limpa a dúvida e diz o horário real da estação', () => {
    const out = resolveLateAck(ack({}), 'off', Date.now(), fmt);
    expect(out.clearUncertain).toBe(true);
    expect(out.feedback).toEqual({ type: 'success', message: 'Parada confirmada pela estação às 03:04:45, depois que a conexão voltou.' });
    expect(resolveLateAck(ack({ reason: 'already_off' }), 'off', Date.now(), fmt).feedback.message).toContain('já estava desligada');
  });

  it('WEB-5812-05 resultado incompleto ou desconhecido mantém o aviso e a parada de segurança', () => {
    expect(resolveLateAck(ack({ result: 'failed' }), 'off', Date.now(), fmt).clearUncertain).toBe(false);
    expect(resolveLateAck(ack({ evidence: 'unknown_after_reset', reason: 'execution_unknown_after_reset' }), 'off', Date.now(), fmt).clearUncertain).toBe(false);
    expect(resolveLateAck(ack({ status: 'started', action: 'on', reason: 'power_loss_reset' }), 'on', Date.now(), fmt).clearUncertain).toBe(false);
  });

  it('WEB-5812-06 ON entregue tarde avisa que a válvula ligou (o botão Parar vem do estado da estação)', () => {
    const out = resolveLateAck(ack({ status: 'started', action: 'on', result: null, reason: null }), 'on', Date.now(), fmt);
    expect(out.clearUncertain).toBe(true);
    expect(out.feedback.type).toBe('warning');
    expect(out.feedback.message).toContain('ligou a válvula');
  });

  it('WEB-5812-07 a linha de status mostra a parada confirmada tarde', () => {
    const line = resolveValveStatusLine({
      isBusy: false, isOnline: true, otaActive: false, confirmationUncertain: false, feedback: null,
      lastConfirmation: { action: 'parar', atMs: Date.parse('2026-12-12T06:04:45Z'), late: true }, formatTime: fmt,
    });
    expect(line).toEqual({ tone: 'success', text: 'Válvula fechada, confirmado pela estação às 03:04:45, depois que a conexão voltou.' });
  });

  it('WEB-5812-08 o hook só começa a escuta tardia depois de um timeout com o comando aceito, e a cancela no próximo clique', () => {
    const hook = src('features/irrigation/hooks/useValveControl.ts');
    expect(hook).toContain("(err as Error)?.message === 'TIMEOUT_ACK' && httpAccepted && serverCommandId && outcome.shouldMarkUncertain");
    const click = hook.slice(hook.indexOf('const triggerValveToggle'), hook.indexOf('abortControllerRef.current?.abort();\n    const controller'));
    expect(click).toContain('lateAbortRef.current?.abort();');
  });
});

describe('web 5.81.2 — cartão pausado pelo modo seguro (WEB-SURVIVAL-01)', () => {
  it('WEB-5812-09 TB-33 de 12/12: sd_ok=false com safe=crash mostra "pausado de propósito", não falha de SPI', () => {
    const t = parseTelemetryItem({ timestamp: 1797054747, sys: { sd_ok: false, safe: 'crash' } });
    expect(t.sdPausedBySafeMode).toBe(true);
    expect(t.hardwareAlerts[0]).toContain('pausado de propósito pelo modo seguro');
    expect(t.hardwareAlerts.join(' ')).not.toContain('SPI');
  });

  it('WEB-5812-10 sem modo seguro (ou só por energia) o cartão fora continua sendo falha', () => {
    for (const sys of [{ sd_ok: false }, { sd_ok: false, safe: 'power' }]) {
      const t = parseTelemetryItem({ timestamp: 1797054747, sys });
      expect(t.sdPausedBySafeMode).toBe(false);
      expect(t.hardwareAlerts[0]).toContain('falha de comunicação SPI');
    }
    expect(parseTelemetryItem({ timestamp: 1797054747, sys: { sd_ok: true, safe: 'crash' } }).sdPausedBySafeMode).toBe(false);
  });
});
