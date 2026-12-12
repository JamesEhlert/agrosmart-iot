/**
 * web 5.81.1 — WEB-ACK-FALSO-01/02/03: "parada confirmada" sem a estação (incidente de 12/12/2026).
 *
 * 02:56:57Z rega manual de 600 s confirmada pela estação (ACK real). O roteador foi desligado e,
 * às 02:57:12.591Z, o titular pediu a parada (app-1797044232591-062330). A estação NUNCA recebeu
 * o OFF (serial: "Regando... restante ~508s" às 02:58:28Z), mas às 02:57:16.219Z o site mostrou
 * "Irrigação encerrada" porque a leitura "mais nova" da AWS era da fila do cartão (seq 256841,
 * horário da placa ~9 h antes, válvula 0) e a regra antiga aceitava "já estava desligada".
 * Depois a tela escondeu por 5 min o Firestore (válvula aberta) e só oferecia "Irrigar" (409).
 */
import { readFileSync } from 'node:fs';
import { resolve } from 'node:path';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';

vi.mock('firebase/firestore', async (orig) => {
  const actual = await orig<typeof import('firebase/firestore')>();
  return {
    ...actual,
    doc: () => ({ path: 'devices/D1/commands/C1' }),
    // Firestore só com "pending" (a estação não recebeu nada)
    onSnapshot: (_r: unknown, _o: unknown, next: (s: unknown) => void) => {
      next({ exists: () => true, data: () => ({ command_id: 'C1', last_status: 'pending', action: 'off' }), metadata: { fromCache: false, hasPendingWrites: false } });
      return () => undefined;
    },
    getDocFromServer: async () => ({ exists: () => true, data: () => ({ command_id: 'C1', last_status: 'pending', action: 'off' }) }),
  };
});

import { ACK_TELEMETRY_CLOCK_SKEW_S, telemetryConfirms, waitForCommandAck } from '../features/irrigation/api/commandApi';
import { classifyValveCommandError } from '../features/irrigation/hooks/useValveControl';
import { translateEventReason } from '../features/events/model/event.types';
import { ConflictException } from '../shared/api/httpClient';

const src = (p: string) => readFileSync(resolve(__dirname, '..', p), 'utf8');
/** Leitura da fila do cartão que a AWS devolveu como "mais nova" em 12/12 (horário da placa estimado). */
const LEITURA_VELHA = { valveState: 0, seq: 256841, deviceTs: 1_797_010_253 };

describe('web 5.81.1 — parada não pode ser confirmada por leitura velha', () => {
  beforeEach(() => { vi.useFakeTimers(); vi.setSystemTime(new Date('2026-12-12T02:57:13.011Z')); });
  afterEach(() => { vi.useRealTimers(); });

  it('WEB-5811-01 replay do incidente: base = leitura = seq 256841 (válvula 0) -> OFF NÃO confirmado', async () => {
    const readValve = vi.fn(async () => ({ ...LEITURA_VELHA }));
    const p = waitForCommandAck({ deviceId: 'D1', commandId: 'C1', expectedAction: 'off', targetStatuses: ['done', 'failed', 'error', 'publish_failed'], timeoutMs: 20_000, readValve });
    const erro = p.catch((e: Error) => e.message);
    await vi.advanceTimersByTimeAsync(20_000);
    expect(await erro).toBe('TIMEOUT_ACK');
    expect(readValve.mock.calls.length).toBeGreaterThan(2);
  });

  it('WEB-5811-02 leitura nova e pós-comando com a válvula 0 confirma (caminho bom continua)', async () => {
    const agora = () => Math.floor(Date.now() / 1000);
    const readValve = vi.fn()
      .mockImplementationOnce(async () => ({ valveState: 1, seq: 257985, deviceTs: agora() - 15 }))
      .mockImplementation(async () => ({ valveState: 0, seq: 257986, deviceTs: agora() }));
    const p = waitForCommandAck({ deviceId: 'D1', commandId: 'C1', expectedAction: 'off', targetStatuses: ['done', 'failed'], timeoutMs: 20_000, readValve });
    await vi.advanceTimersByTimeAsync(3_000);
    expect(await p).toMatchObject({ status: 'done', resolvedBy: 'telemetry' });
  });

  it('WEB-5811-03 folga do relógio é pequena (≤ 10 s) e a regra pura recusa a leitura velha', () => {
    expect(ACK_TELEMETRY_CLOCK_SKEW_S).toBeGreaterThan(0);
    expect(ACK_TELEMETRY_CLOCK_SKEW_S).toBeLessThanOrEqual(10);
    const notBefore = Math.floor(Date.parse('2026-12-12T02:57:13Z') / 1000) - ACK_TELEMETRY_CLOCK_SKEW_S;
    expect(telemetryConfirms('off', LEITURA_VELHA, LEITURA_VELHA, notBefore)).toBe(false);
    expect(telemetryConfirms('on', { valveState: 0, seq: 1, deviceTs: notBefore }, { valveState: 1, seq: 2, deviceTs: notBefore - 3600 }, notBefore)).toBe(false);
  });
});

describe('web 5.81.1 — a tela não esconde a válvula aberta', () => {
  it('WEB-5811-04 parada confirmada pela leitura segura a tela só por ACK_STATE_OVERRIDE_MS (10 s)', () => {
    const hook = src('features/irrigation/hooks/useValveControl.ts');
    expect(hook).toContain('setAckOverride({ open: false, untilMs: nowMs + ACK_STATE_OVERRIDE_MS,');
    expect(hook).not.toMatch(/TELEMETRY_OVERRIDE_MS\s*=/);
  });

  it('WEB-5811-05 409 "reserva (manual)" vira "Enviar parada de segurança"; agenda e outros não mudam', () => {
    const manual = new ConflictException("Conflict: Estação ocupada por uma irrigação ou reserva (manual). Envie action='off' para forçar fechamento.");
    const out = classifyValveCommandError(manual, false, false);
    expect(out.shouldMarkUncertain).toBe(true);
    expect(out.feedback.message).toContain('Enviar parada de segurança');
    const agenda = classifyValveCommandError(new ConflictException('Conflict: Estação ocupada por uma irrigação ou reserva (schedule).'), false, false);
    expect(agenda.shouldMarkUncertain).toBe(false);
    expect(classifyValveCommandError(new ConflictException('Conflito'), false, false).shouldMarkUncertain).toBe(false);
  });

  it('WEB-5811-06 diagnóstico: a leitura vai em telemetry_seq/device_ts (não sobrescreve o seq do registro)', () => {
    const api = src('features/irrigation/api/commandApi.ts');
    expect(api).toContain('telemetry_seq: r?.seq ?? null, device_ts: r?.deviceTs ?? null');
    expect(api).not.toContain('seq: r?.seq ?? null,\n');
  });

  it('WEB-5811-08 motivo do firmware 5.33.0 (OFF atrasado recusado) tem texto em português', () => {
    expect(translateEventReason('stale_off_newer_irrigation')).toMatch(/atrasado ignorado/);
  });

  it('WEB-5811-07 versão 5.81.1 ou posterior', () => {
    expect(JSON.parse(readFileSync(resolve(__dirname, '../../package.json'), 'utf8')).version).toMatch(/^5\.(8[1-9]|9\d)\.\d+$/);
  });
});
