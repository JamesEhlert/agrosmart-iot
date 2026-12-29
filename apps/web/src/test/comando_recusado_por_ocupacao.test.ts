/**
 * Web v5.90.0 — WEB-CMD-MSG-01: o motivo do 409 do comando vem do código `reason` (SendCommand 5.49.0+),
 * não mais de uma frase lida por expressão regular. O texto continua valendo como plano B.
 */
import { describe, expect, it } from 'vitest';
import {
  classifyCommandConflict,
  classifyValveCommandError,
  COMMAND_CONFLICT_MESSAGES,
} from '../features/irrigation/hooks/useValveControl';
import { ConflictException } from '../shared/api/httpClient';

/** Frases que a SendCommand manda hoje (o teste da própria função trava esse texto). */
const TEXTO_AGENDA = 'Conflict: Estação ocupada por uma irrigação ou reserva (schedule).';
const TEXTO_MANUAL = "Conflict: Estação ocupada por uma irrigação ou reserva (manual). Envie action='off' para forçar fechamento.";

const conflict = (message: string, reason?: string) => new ConflictException(message, undefined, reason);

describe('WEB-CMD-MSG-01: motivo da recusa 409 do comando', () => {
  it.each([
    ['valve_busy_schedule', 'schedule'],
    ['valve_busy_manual', 'manual'],
    ['valve_busy', 'busy'],
    ['ota_in_progress', 'ota'],
    ['ota_valve_busy', 'ota'],
    ['command_id_conflict', 'command_id'],
    ['command_id_params_conflict', 'command_id'],
  ] as const)('código %s vira "%s", com qualquer texto', (reason, kind) => {
    expect(classifyCommandConflict(reason, 'texto que o servidor resolveu mudar')).toBe(kind);
    expect(classifyCommandConflict(reason, undefined)).toBe(kind);
  });

  it('o código vence o texto quando os dois discordam', () => {
    expect(classifyCommandConflict('valve_busy_schedule', TEXTO_MANUAL)).toBe('schedule');
    expect(classifyCommandConflict('ota_in_progress', TEXTO_AGENDA)).toBe('ota');
  });

  it('função antiga, sem código: o texto ainda classifica agenda e manual', () => {
    expect(classifyCommandConflict(undefined, TEXTO_AGENDA)).toBe('schedule');
    expect(classifyCommandConflict(undefined, TEXTO_MANUAL)).toBe('manual');
    expect(classifyCommandConflict('', TEXTO_MANUAL)).toBe('manual');
  });

  it('código que este site não conhece: o texto serve de plano B; sem texto conhecido vira "outro"', () => {
    expect(classifyCommandConflict('valve_busy_algo_novo', TEXTO_MANUAL)).toBe('manual');
    expect(classifyCommandConflict('valve_busy_algo_novo', 'Conflito')).toBe('other');
    expect(classifyCommandConflict(undefined, undefined)).toBe('other');
  });

  it('cada motivo tem a sua frase, em português, sem texto cru do servidor', () => {
    const frases = Object.values(COMMAND_CONFLICT_MESSAGES);
    expect(new Set(frases).size).toBe(frases.length);
    for (const frase of frases) {
      expect(frase).not.toMatch(/Conflict|schedule|manual\)|command_id|ota_/);
      expect(frase.length).toBeGreaterThan(30);
    }
    expect(COMMAND_CONFLICT_MESSAGES.ota).toContain('atualizando o firmware');
    expect(COMMAND_CONFLICT_MESSAGES.busy).toContain('ocupada com outra irrigação');
  });

  it('rega manual guardada no servidor continua oferecendo a parada de segurança, pelo código ou pelo texto', () => {
    const peloCodigo = classifyValveCommandError(conflict('qualquer texto', 'valve_busy_manual'), false, false);
    expect(peloCodigo.shouldMarkUncertain).toBe(true);
    expect(peloCodigo.feedback.message).toContain('Enviar parada de segurança');
    const peloTexto = classifyValveCommandError(conflict(TEXTO_MANUAL), false, false);
    expect(peloTexto.shouldMarkUncertain).toBe(true);
    expect(peloTexto.feedback.message).toBe(peloCodigo.feedback.message);
  });

  it('agenda regando, atualização em andamento e pedido repetido: recusa clara, sem marcar dúvida', () => {
    for (const reason of ['valve_busy_schedule', 'valve_busy', 'ota_in_progress', 'command_id_conflict']) {
      const out = classifyValveCommandError(conflict('x', reason), false, false);
      expect(out.shouldMarkUncertain, reason).toBe(false);
      expect(out.feedback.type, reason).toBe('warning');
      expect(out.cooldownSec, reason).toBeGreaterThan(0);
    }
    expect(classifyValveCommandError(conflict('x', 'ota_in_progress'), false, false).feedback.message).toBe(
      COMMAND_CONFLICT_MESSAGES.ota,
    );
  });

  it('a dúvida que já existia antes do pedido não é apagada por uma recusa', () => {
    expect(classifyValveCommandError(conflict('x', 'valve_busy_schedule'), true, false).shouldMarkUncertain).toBe(true);
  });

  it('depois que o servidor aceitou o pedido, um 409 não é tratado como recusa definitiva', () => {
    const out = classifyValveCommandError(conflict('x', 'valve_busy_schedule'), false, true);
    expect(out.feedback.message).not.toBe(COMMAND_CONFLICT_MESSAGES.schedule);
  });
});
