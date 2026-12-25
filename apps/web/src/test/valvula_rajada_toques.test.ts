// @vitest-environment jsdom
/**
 * WEB-TAP-BURST-01 (web 5.88.0): toques em sequência rápida no botão da válvula.
 *
 * Nasceu do teste TB-63 de 24/12/2026 (convidado, site 5.87.0 no ar). O registro de diagnóstico
 * mostrou LIGAR aceito, DESLIGAR 0,17 s depois de o botão destravar e LIGAR de novo 0,05 s depois
 * de destravar outra vez (este barrado só pelo limite do convidado no servidor). Ninguém reage em
 * 0,05 s: eram toques da mesma sequência, cada um pegando o botão já com a ação trocada.
 *
 * Aqui o cartão de verdade (`ValveControlCard`) é montado num navegador de mentira (jsdom) e o
 * hook do comando é um dublê: o teste conduz o estado (aguardando, válvula aberta, pausa) e conta
 * quantos comandos o cartão pediu.
 */
import { act, createElement } from 'react';
import { createRoot, type Root } from 'react-dom/client';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import type { DeviceModel } from '../features/devices/model/device.types';
import {
  STOP_BURST_MAX_MS,
  STOP_TO_START_GUARD_MS,
  TAP_BURST_QUIET_MS,
  initialValveButtonMemory,
  isTapPartOfBurst,
  nextValveButtonMemory,
} from '../features/irrigation/components/valveControlView';

const hook = vi.hoisted(() => ({
  state: {
    phase: 'idle' as string,
    isValveOpen: false,
    cooldownSec: 0,
    confirmationUncertain: false,
    isValvePending: false,
    lateConfirmation: null,
    feedback: null,
    remainingText: '--:--',
  },
  triggerValveToggle: vi.fn(),
  requestValveStop: vi.fn(),
  log: vi.fn(),
}));

vi.mock('../features/irrigation/hooks/useValveControl', () => ({
  useValveControl: () => ({
    ...hook.state,
    triggerValveToggle: hook.triggerValveToggle,
    requestValveStop: hook.requestValveStop,
  }),
}));
vi.mock('../features/auth/hooks/useAuth', () => ({ useAuth: () => ({ isDemoUser: false }) }));
vi.mock('../shared/ui/Feedback.providers', () => ({ useConfirm: () => async () => true }));
vi.mock('../shared/ui/InfoTip', () => ({ InfoTip: () => null }));
vi.mock('../shared/lib/diagnostics', () => ({ logWebDiagnostic: hook.log }));
vi.mock('react-router-dom', () => ({ Link: () => null }));

import { ValveControlCard } from '../features/irrigation/components/ValveControlCard';

(globalThis as { IS_REACT_ACT_ENVIRONMENT?: boolean }).IS_REACT_ACT_ENVIRONMENT = true;

const DEVICE = {
  id: 'estacao-exemplo-01',
  isOnline: true,
  otaStatus: null,
  state: { valveOpen: false, valvePending: false, valveOrigin: null, valveEndsAt: null },
  settings: { manualDurationS: 240, targetMoisture: 60, telemetryIntervalMs: 60_000 },
} as unknown as DeviceModel;

let host: HTMLDivElement;
let root: Root;

function render(): void {
  act(() => {
    root.render(createElement(ValveControlCard, { device: DEVICE, onTelemetryRefreshRequested: () => undefined }));
  });
}
/** Muda o estado do dublê do hook e redesenha o cartão. */
function set(patch: Partial<typeof hook.state>): void {
  Object.assign(hook.state, patch);
  render();
}
function mainButton(): HTMLButtonElement {
  const b = host.querySelector<HTMLButtonElement>('button.h-14');
  if (!b) throw new Error('botão principal não encontrado');
  return b;
}
/** Um toque como o navegador entrega: na camada quando o botão está inativo, no botão quando não. */
function tap(): void {
  const catcher = host.querySelector('[data-testid="valve-tap-catcher"]');
  act(() => {
    if (catcher) catcher.dispatchEvent(new Event('pointerdown', { bubbles: true }));
    else mainButton().click();
  });
}
function advance(ms: number): void {
  act(() => {
    vi.advanceTimersByTime(ms);
  });
}

beforeEach(() => {
  vi.useFakeTimers();
  vi.setSystemTime(new Date('2026-12-24T04:20:25.000Z'));
  Object.assign(hook.state, {
    phase: 'idle',
    isValveOpen: false,
    cooldownSec: 0,
    confirmationUncertain: false,
    isValvePending: false,
    lateConfirmation: null,
    feedback: null,
    remainingText: '--:--',
  });
  hook.triggerValveToggle.mockReset();
  hook.requestValveStop.mockReset();
  hook.log.mockReset();
  host = document.createElement('div');
  document.body.appendChild(host);
  root = createRoot(host);
  render();
});

afterEach(() => {
  act(() => root.unmount());
  host.remove();
  vi.useRealTimers();
});

describe('WEB-TAP-BURST-01 regra pura', () => {
  it('WEB-588-01 toque logo depois de um toque ignorado faz parte da sequência; depois da pausa, não', () => {
    expect(isTapPartOfBurst('start', 10_000, null, 0)).toBe(false);
    expect(isTapPartOfBurst('start', 10_000, 10_000 - (TAP_BURST_QUIET_MS - 1), 0)).toBe(true);
    expect(isTapPartOfBurst('start', 10_000, 10_000 - TAP_BURST_QUIET_MS, 0)).toBe(false);
  });

  it('WEB-588-02 "Parar" só é segurado pela sequência até o teto; "Iniciar" não tem teto', () => {
    const desde = 5_000;
    const ignorado = (agora: number) => agora - 100;
    expect(isTapPartOfBurst('stop', desde + 500, ignorado(desde + 500), desde)).toBe(true);
    expect(isTapPartOfBurst('stop', desde + STOP_BURST_MAX_MS, ignorado(desde + STOP_BURST_MAX_MS), desde)).toBe(false);
    expect(isTapPartOfBurst('start', desde + 60_000, ignorado(desde + 60_000), desde)).toBe(true);
  });

  it('WEB-588-03 a parada pedida na tela (Parar, espera, Iniciar) arma a trava de 2 s do Iniciar', () => {
    let m = initialValveButtonMemory('stop', 0);
    m = nextValveButtonMemory(m, 'none', 1_000);
    m = nextValveButtonMemory(m, 'start', 2_300);
    expect(m.startGuardUntilMs).toBe(2_300 + STOP_TO_START_GUARD_MS);
    expect(m.actionSinceMs).toBe(2_300);
    expect(m.lastRealAction).toBe('start');
  });
});

describe('WEB-TAP-BURST-01 no cartão da válvula', () => {
  it('WEB-588-04 sequência do TB-63: o toque que pega o botão recém-destravado como "Parar" não para a rega', () => {
    tap(); // 1º toque: inicia
    expect(hook.triggerValveToggle).toHaveBeenCalledTimes(1);
    set({ phase: 'waiting_ack' });
    advance(400);
    tap(); // 2º toque: botão aguardando, ignorado
    advance(400);
    tap(); // 3º toque: idem
    // a estação confirmou: botão vira "Parar", travado 1 s
    set({ phase: 'idle', isValveOpen: true, cooldownSec: 1 });
    advance(450);
    tap(); // 4º toque: travado pela pausa
    advance(450);
    tap(); // 5º toque: idem
    advance(170);
    set({ cooldownSec: 0 }); // destravou
    expect(mainButton().disabled).toBe(false);
    expect(mainButton().textContent).toContain('Parar irrigação');
    advance(170);
    tap(); // 6º toque, 0,17 s depois de destravar (o do registro de 04:20:27.651Z)
    expect(hook.requestValveStop).not.toHaveBeenCalled();
    expect(hook.triggerValveToggle).toHaveBeenCalledTimes(1);
    expect(hook.log).toHaveBeenCalledWith('INFO', 'ui.valve.tap_ignored', expect.objectContaining({ reason: 'burst' }));
  });

  it('WEB-588-05 depois de uma pausa de quem tocou, "Parar" vale no primeiro toque', () => {
    tap();
    set({ phase: 'waiting_ack' });
    advance(300);
    tap(); // ignorado
    set({ phase: 'idle', isValveOpen: true, cooldownSec: 1 });
    advance(1_000);
    set({ cooldownSec: 0 });
    advance(TAP_BURST_QUIET_MS);
    tap();
    expect(hook.requestValveStop).toHaveBeenCalledTimes(1);
  });

  it('WEB-588-06 segurança: quem não para de tocar em "Parar" é atendido ao fim do teto', () => {
    tap();
    set({ phase: 'waiting_ack' });
    advance(300);
    tap();
    set({ phase: 'idle', isValveOpen: true, cooldownSec: 1 });
    for (let t = 0; t < 1_000; t += 250) {
      advance(250);
      tap();
    }
    set({ cooldownSec: 0 });
    let tentativas = 0;
    while (hook.requestValveStop.mock.calls.length === 0 && tentativas < 20) {
      advance(250);
      tap();
      tentativas += 1;
    }
    expect(hook.requestValveStop).toHaveBeenCalledTimes(1);
    // 1 s de pausa + no máximo o que falta para o teto, contado de quando o botão virou "Parar"
    expect(1_000 + tentativas * 250).toBeLessThanOrEqual(STOP_BURST_MAX_MS + 250);
  });

  it('WEB-588-07 depois da parada pedida na tela, a sequência de toques nunca inicia outra rega', () => {
    set({ isValveOpen: true });
    tap(); // parar (primeiro toque, vale)
    expect(hook.requestValveStop).toHaveBeenCalledTimes(1);
    set({ phase: 'waiting_ack' });
    advance(300);
    tap();
    set({ phase: 'idle', isValveOpen: false, cooldownSec: 1 });
    advance(1_000);
    set({ cooldownSec: 0 });
    // continua tocando a cada 0,3 s por 10 s: nenhum "Iniciar" sai
    for (let t = 0; t < 10_000; t += 300) {
      advance(300);
      tap();
    }
    expect(hook.triggerValveToggle).not.toHaveBeenCalled();
    // parou de tocar: o próximo toque vale
    advance(TAP_BURST_QUIET_MS);
    tap();
    expect(hook.triggerValveToggle).toHaveBeenCalledTimes(1);
  });

  it('WEB-588-08 um toque só, sem sequência: "Iniciar" depois da parada na tela espera os 2 s e depois vale', () => {
    set({ isValveOpen: true });
    tap();
    set({ phase: 'waiting_ack' });
    set({ phase: 'idle', isValveOpen: false, cooldownSec: 1 });
    advance(1_000);
    set({ cooldownSec: 0 });
    // 1 s depois da confirmação: a pausa acabou, mas a trava de 2 s ainda segura o botão
    expect(mainButton().disabled).toBe(true);
    advance(STOP_TO_START_GUARD_MS - 1_000 + 100);
    expect(mainButton().disabled).toBe(false);
    tap();
    expect(hook.triggerValveToggle).toHaveBeenCalledTimes(1);
  });

  it('WEB-588-09 Enter segurado não repete o comando e fica no registro', () => {
    const evento = new KeyboardEvent('keydown', { key: 'Enter', repeat: true, bubbles: true, cancelable: true });
    act(() => {
      mainButton().dispatchEvent(evento);
    });
    expect(evento.defaultPrevented).toBe(true);
    expect(hook.log).toHaveBeenCalledWith('INFO', 'ui.valve.tap_ignored', expect.objectContaining({ reason: 'key_repeat' }));
    // o clique que viria da tecla presa é tratado como parte da sequência
    tap();
    expect(hook.triggerValveToggle).not.toHaveBeenCalled();
  });

  it('WEB-588-10 toque em botão inativo fica no registro de diagnóstico', () => {
    set({ phase: 'waiting_ack' });
    tap();
    expect(hook.log).toHaveBeenCalledWith(
      'INFO',
      'ui.valve.tap_ignored',
      expect.objectContaining({ reason: 'disabled', button_tone: 'busy' }),
    );
  });
});
