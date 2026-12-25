// @vitest-environment jsdom
/**
 * Comando da válvula exercitado pelo próprio hook (`useValveControl`), sem ler o código-fonte como
 * texto. Nasceu da auditoria do front de 21/12/2026 (WEB-TEST-01, TA-59): três defeitos plantados de
 * propósito passavam por todos os testes. Cada bloco aqui reprova um deles:
 *
 *  - mutação B: tirar a trava do duplo clique            -> "dois pedidos seguidos mandam 1 comando";
 *  - mutação F: aceitar qualquer resposta como parada    -> "resposta de LIGAR não confirma uma parada";
 *  - WEB-NAV-ACK-01: sair da tela durante a espera       -> "a escuta fica guardada e resolve ao voltar".
 *
 * A nuvem é de mentira (`commandApi` e `httpClient` trocados por dublês); o hook, o armazenamento da
 * aba (`sessionStorage`) e as regras de confirmação são os de verdade.
 */
import { act, createElement } from 'react';
import { createRoot } from 'react-dom/client';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import type { DeviceModel } from '../features/devices/model/device.types';
import type { CommandAckEvent } from '../features/irrigation/model/command.types';

const api = vi.hoisted(() => ({
  sendValveCommand: vi.fn(),
  waitForCommandAck: vi.fn(),
  seq: 0,
}));

vi.mock('../features/irrigation/api/commandApi', () => ({
  LATE_ACK_WATCH_MS: 65 * 60_000,
  LATE_ACK_SERVER_CHECK_MS: 30_000,
  generateClientCommandId: (prefix: string) => `${prefix}-cliente-${++api.seq}`,
  sendValveCommand: api.sendValveCommand,
  waitForCommandAck: api.waitForCommandAck,
}));
vi.mock('../features/telemetry/api/telemetryApi', () => ({ fetchLatestValveReading: vi.fn() }));
vi.mock('../features/auth/hooks/useAuth', () => ({
  useAuth: () => ({ isDemoUser: false, user: { uid: 'uid-de-teste' }, demoSessionId: null, isAuthLoading: false, userRole: 'admin' }),
}));
vi.mock('../shared/lib/diagnostics', () => ({ logWebDiagnostic: vi.fn() }));
vi.mock('../shared/api/httpClient', () => {
  class ApiException extends Error {
    statusCode: number;
    reason?: string;
    constructor(statusCode: number, message: string) {
      super(message);
      this.statusCode = statusCode;
      this.name = 'ApiException';
    }
  }
  class ConflictException extends ApiException {}
  class ForbiddenException extends ApiException {}
  class TooManyRequestsException extends ApiException {
    retryAfterSec = 60;
  }
  return { ApiException, ConflictException, ForbiddenException, TooManyRequestsException };
});

import { isRequestWithoutAnswer, useValveControl } from '../features/irrigation/hooks/useValveControl';
import { ApiException } from '../shared/api/httpClient';
import { readUncertainty, storeUncertainty } from '../features/irrigation/model/valveCommandStatus';

(globalThis as { IS_REACT_ACT_ENVIRONMENT?: boolean }).IS_REACT_ACT_ENVIRONMENT = true;

const DEVICE_ID = 'estacao-exemplo-01';
const LATE_KEY = `agro:valve-late-ack:${DEVICE_ID}`;

function device(valveOpen: boolean): DeviceModel {
  return {
    id: DEVICE_ID,
    isOnline: true,
    state: { valveOpen, valvePending: false, reservationExpiresEpoch: null, valveOrigin: null, valveEndsAt: null },
    settings: { manualDurationS: 60 },
  } as unknown as DeviceModel;
}

function ack(over: Partial<CommandAckEvent>): CommandAckEvent {
  return {
    commandId: 'srv-1',
    status: 'done',
    result: 'success',
    action: 'off',
    duration: null,
    reason: null,
    error: null,
    updatedAt: new Date(),
    ...over,
  };
}

type Hook = ReturnType<typeof useValveControl>;

/** Monta o hook num componente mínimo (sem biblioteca de teste de tela). */
function mountValveHook(dev: DeviceModel) {
  const box: { current: Hook | null } = { current: null };
  const refresh = vi.fn();
  const Probe = () => {
    box.current = useValveControl(dev, refresh);
    return null;
  };
  const root = createRoot(document.createElement('div'));
  act(() => {
    root.render(createElement(Probe));
  });
  return {
    get hook(): Hook {
      if (!box.current) throw new Error('hook não montado');
      return box.current;
    },
    unmount: () => act(() => root.unmount()),
  };
}

/** Espera do ACK que só termina quando o hook cancela (como a de verdade faz ao sair da tela). */
function waitUntilAborted({ signal }: { signal?: AbortSignal }): Promise<CommandAckEvent> {
  return new Promise((_, reject) => {
    signal?.addEventListener('abort', () => reject(new DOMException('Requisição cancelada', 'AbortError')));
  });
}

const flush = () => act(async () => { await new Promise((r) => setTimeout(r, 0)); });

beforeEach(() => {
  sessionStorage.clear();
  storeUncertainty(DEVICE_ID, false);
  api.sendValveCommand.mockReset();
  api.waitForCommandAck.mockReset();
  api.seq = 0;
});

afterEach(() => {
  vi.useRealTimers();
});

describe('comando da válvula: trava do duplo pedido (TA-59, mutação B)', () => {
  it('WEB-587-01 dois pedidos seguidos, antes de qualquer resposta, mandam 1 comando só', async () => {
    api.sendValveCommand.mockImplementation(() => new Promise(() => undefined));
    const h = mountValveHook(device(false));
    await act(async () => {
      void h.hook.triggerValveToggle(60);
      void h.hook.triggerValveToggle(60);
    });
    expect(api.sendValveCommand).toHaveBeenCalledTimes(1);
    expect(api.sendValveCommand.mock.calls[0][0]).toMatchObject({ deviceId: DEVICE_ID, action: 'on', durationSeconds: 60 });
    h.unmount();
  });

  it('WEB-587-02 a dúvida é gravada ANTES de o pedido sair (write-ahead)', async () => {
    let uncertainAtSend: boolean | null = null;
    api.sendValveCommand.mockImplementation(() => {
      uncertainAtSend = readUncertainty(DEVICE_ID);
      return new Promise(() => undefined);
    });
    const h = mountValveHook(device(false));
    await act(async () => {
      void h.hook.triggerValveToggle(60);
    });
    expect(uncertainAtSend).toBe(true);
    h.unmount();
  });
});

describe('comando da válvula: parada só vale com resposta de parada (TA-59, mutação F)', () => {
  it('WEB-587-03 resposta "done/success" de LIGAR não confirma uma parada: a dúvida continua', async () => {
    api.sendValveCommand.mockResolvedValue({ ok: true, commandId: 'srv-1', message: 'ok' });
    api.waitForCommandAck.mockResolvedValue(ack({ action: 'on' }));
    const h = mountValveHook(device(true));
    await act(async () => {
      await h.hook.requestValveStop();
    });
    expect(api.sendValveCommand.mock.calls[0][0]).toMatchObject({ action: 'off', durationSeconds: 0 });
    expect(h.hook.confirmationUncertain).toBe(true);
    expect(readUncertainty(DEVICE_ID)).toBe(true);
    expect(h.hook.feedback?.type).toBe('warning');
    h.unmount();
  });

  it('WEB-587-04 resposta "done/success" de PARAR confirma, limpa a dúvida e nada é reenviado', async () => {
    api.sendValveCommand.mockResolvedValue({ ok: true, commandId: 'srv-1', message: 'ok' });
    api.waitForCommandAck.mockResolvedValue(ack({ action: 'off' }));
    const h = mountValveHook(device(true));
    await act(async () => {
      await h.hook.requestValveStop();
    });
    expect(h.hook.confirmationUncertain).toBe(false);
    expect(readUncertainty(DEVICE_ID)).toBe(false);
    expect(h.hook.feedback?.type).toBe('success');
    expect(api.sendValveCommand).toHaveBeenCalledTimes(1);
    h.unmount();
  });

  it('WEB-587-05 parada com resultado desconhecido depois de queda de energia mantém a dúvida', async () => {
    api.sendValveCommand.mockResolvedValue({ ok: true, commandId: 'srv-1', message: 'ok' });
    api.waitForCommandAck.mockResolvedValue(ack({ action: 'off', reason: 'power_loss_reset' }));
    const h = mountValveHook(device(true));
    await act(async () => {
      await h.hook.requestValveStop();
    });
    expect(readUncertainty(DEVICE_ID)).toBe(true);
    h.unmount();
  });
});

describe('sair do Monitor durante a espera (WEB-NAV-ACK-01, TA-59 R1)', () => {
  it('WEB-587-06 a escuta do MESMO comando fica guardada e o pedido nunca é reenviado', async () => {
    api.sendValveCommand.mockResolvedValue({ ok: true, commandId: 'srv-1', message: 'ok' });
    api.waitForCommandAck.mockImplementation(waitUntilAborted);
    const h = mountValveHook(device(false));
    await act(async () => {
      void h.hook.triggerValveToggle(60);
      await Promise.resolve();
    });
    await flush();
    expect(api.waitForCommandAck).toHaveBeenCalledTimes(1);

    h.unmount(); // a pessoa foi para Gráficos
    await flush();

    expect(readUncertainty(DEVICE_ID)).toBe(true);
    const saved = JSON.parse(sessionStorage.getItem(LATE_KEY) ?? 'null');
    expect(saved).toMatchObject({ v: 1, deviceId: DEVICE_ID, commandId: 'srv-1', action: 'on', leftScreen: true });
    expect(saved.owner).toBe('uid-de-teste|');
    expect(typeof saved.sentAtMs).toBe('number');
    expect(api.sendValveCommand).toHaveBeenCalledTimes(1);
  });

  it('WEB-587-07 ao voltar, a confirmação que já estava na nuvem tira a tela da dúvida', async () => {
    api.sendValveCommand.mockResolvedValue({ ok: true, commandId: 'srv-1', message: 'ok' });
    api.waitForCommandAck.mockImplementation(waitUntilAborted);
    const first = mountValveHook(device(false));
    await act(async () => {
      void first.hook.triggerValveToggle(60);
      await Promise.resolve();
    });
    await flush();
    first.unmount();
    await flush();

    // A estação confirmou enquanto a pessoa estava em outra tela.
    api.waitForCommandAck.mockReset();
    api.waitForCommandAck.mockResolvedValue(ack({ status: 'started', result: null, action: 'on', updatedAt: new Date() }));
    const back = mountValveHook(device(true));
    expect(back.hook.confirmationUncertain).toBe(true);
    await flush();

    expect(api.waitForCommandAck).toHaveBeenCalledTimes(1);
    expect(api.waitForCommandAck.mock.calls[0][0]).toMatchObject({ commandId: 'srv-1', expectedAction: 'on', logScope: 'ack.late' });
    expect(back.hook.confirmationUncertain).toBe(false);
    expect(readUncertainty(DEVICE_ID)).toBe(false);
    expect(sessionStorage.getItem(LATE_KEY)).toBeNull();
    expect(back.hook.feedback).toMatchObject({ type: 'success' });
    expect(back.hook.feedback?.message).toContain('enquanto você estava em outra tela');
    expect(api.sendValveCommand).toHaveBeenCalledTimes(1); // só escuta, nunca reenvia
    back.unmount();
  });

  it('WEB-587-08 sair ANTES de a nuvem aceitar o pedido também guarda a escuta (pelo id gerado no navegador)', async () => {
    api.sendValveCommand.mockImplementation(({ signal }: { signal?: AbortSignal }) => waitUntilAborted({ signal }));
    const h = mountValveHook(device(false));
    await act(async () => {
      void h.hook.triggerValveToggle(60);
      await Promise.resolve();
    });
    h.unmount();
    await flush();
    const saved = JSON.parse(sessionStorage.getItem(LATE_KEY) ?? 'null');
    expect(saved).toMatchObject({ commandId: 'app-cliente-1', action: 'on', leftScreen: true });
    expect(readUncertainty(DEVICE_ID)).toBe(true);
  });

  it('WEB-587-09 comando que terminou bem antes de sair não deixa escuta nem dúvida para trás', async () => {
    api.sendValveCommand.mockResolvedValue({ ok: true, commandId: 'srv-1', message: 'ok' });
    api.waitForCommandAck.mockResolvedValue(ack({ status: 'started', result: null, action: 'on' }));
    const h = mountValveHook(device(false));
    await act(async () => {
      await h.hook.triggerValveToggle(60);
    });
    expect(h.hook.confirmationUncertain).toBe(false);
    h.unmount();
    await flush();
    expect(sessionStorage.getItem(LATE_KEY)).toBeNull();
    expect(readUncertainty(DEVICE_ID)).toBe(false);
  });
});

describe('pedido que saiu e ficou sem resposta (WEB-HTTP-LOST-01, web 5.88.0)', () => {
  const semResposta = async (erro: unknown) => {
    api.sendValveCommand.mockRejectedValue(erro);
    api.waitForCommandAck.mockImplementation(waitUntilAborted);
    const h = mountValveHook(device(false));
    await act(async () => {
      await h.hook.triggerValveToggle(60);
    });
    return h;
  };

  it('WEB-588-11 tempo esgotado no envio: a tela escuta o MESMO comando e nada é reenviado', async () => {
    const h = await semResposta(new ApiException(408, 'Tempo limite de 15s excedido na resposta da AWS.'));
    expect(api.sendValveCommand).toHaveBeenCalledTimes(1);
    expect(h.hook.confirmationUncertain).toBe(true);
    expect(api.waitForCommandAck).toHaveBeenCalledTimes(1);
    const enviado = api.sendValveCommand.mock.calls[0][0] as { commandId: string };
    expect(api.waitForCommandAck.mock.calls[0][0]).toMatchObject({
      deviceId: DEVICE_ID,
      commandId: enviado.commandId,
      expectedAction: 'on',
      logScope: 'ack.late',
    });
    h.unmount();
  });

  it('WEB-588-12 a confirmação que chega depois tira a tela da dúvida', async () => {
    api.sendValveCommand.mockRejectedValue(new TypeError('Failed to fetch'));
    let confirmar: (ev: CommandAckEvent) => void = () => undefined;
    api.waitForCommandAck.mockImplementation(() => new Promise<CommandAckEvent>((resolve) => { confirmar = resolve; }));
    const h = mountValveHook(device(false));
    await act(async () => {
      await h.hook.triggerValveToggle(60);
    });
    expect(h.hook.confirmationUncertain).toBe(true);
    await act(async () => {
      confirmar(ack({ status: 'started', result: null, action: 'on', duration: 60 }));
    });
    await flush();
    expect(h.hook.confirmationUncertain).toBe(false);
    expect(readUncertainty(DEVICE_ID)).toBe(false);
    h.unmount();
  });

  it('WEB-588-13 recusa definitiva do servidor (403, 400) não abre escuta nenhuma', async () => {
    for (const erro of [new ApiException(403, 'Ação não permitida.'), new ApiException(400, 'Parâmetros recusados.')]) {
      api.sendValveCommand.mockReset();
      api.waitForCommandAck.mockReset();
      const h = await semResposta(erro);
      expect(api.waitForCommandAck).not.toHaveBeenCalled();
      h.unmount();
    }
  });

  it('WEB-588-14 quais erros contam como "sem resposta"', () => {
    expect(isRequestWithoutAnswer(new ApiException(408, 't'))).toBe(true);
    expect(isRequestWithoutAnswer(new ApiException(502, 't'))).toBe(true);
    expect(isRequestWithoutAnswer(new TypeError('Failed to fetch'))).toBe(true);
    expect(isRequestWithoutAnswer(new ApiException(400, 't'))).toBe(false);
    expect(isRequestWithoutAnswer(new ApiException(403, 't'))).toBe(false);
    expect(isRequestWithoutAnswer(new ApiException(429, 't'))).toBe(false);
    expect(isRequestWithoutAnswer(new DOMException('cancelada', 'AbortError'))).toBe(false);
  });
});
