// @vitest-environment jsdom
/**
 * Web v5.90.0 — FE-REF-01: fim da sessão do convidado (regra, aviso e a guarda de 5 s montada).
 * Substitui os testes que liam o código-fonte do `AppProviders` para travar textos (WEB-554-07/08).
 */
import { act, createElement } from 'react';
import { createRoot, type Root } from 'react-dom/client';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import {
  FAREWELL_NOTICE_KEY,
  GUEST_EXPIRED_NOTICE,
  GUEST_LEFT_NOTICE,
  GUEST_REPLACED_NOTICE,
  GUEST_REVOKED_NOTICE,
  GUEST_SESSION_CHECK_MS,
  classifyFarewell,
  guestSessionVerdict,
  leaveGuestSessionNotice,
} from '../features/guest/model/guestFarewell';
import { useGuestSessionExpiry, type GuestSessionExpiryInput } from '../features/guest/hooks/useGuestSessionExpiry';

(globalThis as { IS_REACT_ACT_ENVIRONMENT?: boolean }).IS_REACT_ACT_ENVIRONMENT = true;

const NOW = 1_800_000_000; // segundos

describe('o passe do convidado ainda vale?', () => {
  const ok = { nowSec: NOW, demoExpiresEpoch: NOW + 60, demoPassClaimed: true, hasSessionClaim: true };

  it('dentro do prazo, resgatado e com a marca da sessão: vale', () => {
    expect(guestSessionVerdict(ok)).toBe('ok');
  });

  it('no segundo exato do prazo já venceu', () => {
    expect(guestSessionVerdict({ ...ok, demoExpiresEpoch: NOW })).toBe('expired');
    expect(guestSessionVerdict({ ...ok, demoExpiresEpoch: NOW + 1 })).toBe('ok');
  });

  it.each([null, undefined, 0, Number.NaN, Number.POSITIVE_INFINITY])(
    'prazo ausente ou ilegível (%s) conta como vencido: falha para o lado seguro',
    (epoch) => {
      expect(guestSessionVerdict({ ...ok, demoExpiresEpoch: epoch })).toBe('expired');
    },
  );

  it('passe não resgatado ou sessão sem a marca: inválida', () => {
    expect(guestSessionVerdict({ ...ok, demoPassClaimed: false })).toBe('invalid');
    expect(guestSessionVerdict({ ...ok, hasSessionClaim: false })).toBe('invalid');
  });

  it('vencido tem prioridade sobre inválido (a despedida fala do tempo)', () => {
    expect(guestSessionVerdict({ ...ok, demoExpiresEpoch: NOW - 1, demoPassClaimed: false })).toBe('expired');
  });
});

describe('aviso deixado para a tela de login', () => {
  beforeEach(() => sessionStorage.clear());

  it('cada texto gravado leva à despedida certa', () => {
    expect(classifyFarewell(GUEST_EXPIRED_NOTICE)).toBe('expired');
    expect(classifyFarewell(GUEST_REPLACED_NOTICE)).toBe('replaced');
    expect(classifyFarewell(GUEST_REVOKED_NOTICE)).toBe('ended');
    expect(classifyFarewell(GUEST_LEFT_NOTICE)).toBe('left');
    expect(classifyFarewell('qualquer outro texto')).toBe('ended');
  });

  it('limpa os identificadores da sessão e grava o aviso', () => {
    sessionStorage.setItem('agrosmart_v5_demo_session_id', 'sessao-exemplo');
    sessionStorage.setItem('agrosmart_v5_demo_device_id', 'estacao-exemplo-01');
    leaveGuestSessionNotice(GUEST_EXPIRED_NOTICE);
    expect(sessionStorage.getItem('agrosmart_v5_demo_session_id')).toBeNull();
    expect(sessionStorage.getItem('agrosmart_v5_demo_device_id')).toBeNull();
    expect(sessionStorage.getItem(FAREWELL_NOTICE_KEY)).toBe(GUEST_EXPIRED_NOTICE);
  });

  it('não sobrescreve um aviso já gravado (a pessoa acabou de sair por conta própria)', () => {
    sessionStorage.setItem(FAREWELL_NOTICE_KEY, GUEST_LEFT_NOTICE);
    leaveGuestSessionNotice(GUEST_REVOKED_NOTICE);
    expect(sessionStorage.getItem(FAREWELL_NOTICE_KEY)).toBe(GUEST_LEFT_NOTICE);
  });

  it('armazenamento que lança ou não existe não derruba a tela', () => {
    const broken = {
      getItem: () => { throw new Error('bloqueado'); },
      setItem: () => { throw new Error('bloqueado'); },
      removeItem: () => { throw new Error('bloqueado'); },
    };
    expect(() => leaveGuestSessionNotice(GUEST_EXPIRED_NOTICE, broken)).not.toThrow();
    expect(() => leaveGuestSessionNotice(GUEST_EXPIRED_NOTICE, null)).not.toThrow();
  });
});

describe('a guarda de 5 s montada', () => {
  let host: HTMLDivElement;
  let root: Root;
  const ended = vi.fn();

  function Probe(props: Omit<GuestSessionExpiryInput, 'onSessionEnded'>) {
    useGuestSessionExpiry({ ...props, onSessionEnded: ended });
    return null;
  }
  const render = (props: Omit<GuestSessionExpiryInput, 'onSessionEnded'>) =>
    act(() => root.render(createElement(Probe, props)));

  beforeEach(() => {
    vi.useFakeTimers();
    vi.setSystemTime(NOW * 1000);
    sessionStorage.clear();
    ended.mockClear();
    host = document.createElement('div');
    document.body.appendChild(host);
    root = createRoot(host);
  });
  afterEach(() => {
    act(() => root.unmount());
    host.remove();
    vi.useRealTimers();
  });

  it('passe valendo: nada acontece; quando o prazo passa, sai na conferência seguinte com a despedida do tempo', () => {
    render({ active: true, demoExpiresEpoch: NOW + 12, demoPassClaimed: true, hasSessionClaim: true });
    expect(ended).not.toHaveBeenCalled();
    act(() => { vi.advanceTimersByTime(2 * GUEST_SESSION_CHECK_MS); }); // 10 s: ainda vale
    expect(ended).not.toHaveBeenCalled();
    act(() => { vi.advanceTimersByTime(GUEST_SESSION_CHECK_MS); }); // 15 s: venceu aos 12 s
    expect(ended).toHaveBeenCalledTimes(1);
    expect(sessionStorage.getItem(FAREWELL_NOTICE_KEY)).toBe(GUEST_EXPIRED_NOTICE);
  });

  it('passe substituído pelo titular (sessão perde a marca): sai na hora com a despedida da substituição', () => {
    render({ active: true, demoExpiresEpoch: NOW + 600, demoPassClaimed: true, hasSessionClaim: true });
    render({ active: true, demoExpiresEpoch: NOW + 600, demoPassClaimed: true, hasSessionClaim: false });
    expect(ended).toHaveBeenCalledTimes(1);
    expect(sessionStorage.getItem(FAREWELL_NOTICE_KEY)).toBe(GUEST_REPLACED_NOTICE);
  });

  it('titular (guarda inativa) nunca é deslogado por ela, mesmo sem prazo nenhum', () => {
    render({ active: false, demoExpiresEpoch: null, demoPassClaimed: false, hasSessionClaim: false });
    act(() => { vi.advanceTimersByTime(10 * GUEST_SESSION_CHECK_MS); });
    expect(ended).not.toHaveBeenCalled();
    expect(sessionStorage.getItem(FAREWELL_NOTICE_KEY)).toBeNull();
  });

  it('ao desmontar, a conferência para', () => {
    render({ active: true, demoExpiresEpoch: NOW + 12, demoPassClaimed: true, hasSessionClaim: true });
    act(() => root.unmount());
    root = createRoot(host);
    vi.advanceTimersByTime(10 * GUEST_SESSION_CHECK_MS);
    expect(ended).not.toHaveBeenCalled();
  });
});
