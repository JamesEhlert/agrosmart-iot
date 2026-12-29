/**
 * web 5.89.0 (WEB-LOGIN-GUEST-01): o login abre em "Convidado". Exercita as funções de verdade;
 * nenhum teste lê código-fonte como texto.
 */
import { describe, expect, it } from 'vitest';
import {
  DEFAULT_LOGIN_TAB,
  LAST_LOGIN_KIND_KEY,
  initialLoginTab,
  loginTabOrder,
  rememberOperatorLogin,
} from '../shared/config/loginDefaults';

function memoryStorage(initial: Record<string, string> = {}) {
  const data = new Map(Object.entries(initial));
  return {
    data,
    getItem: (k: string) => data.get(k) ?? null,
    setItem: (k: string, v: string) => void data.set(k, v),
  };
}
const brokenStorage = {
  getItem: () => {
    throw new Error('bloqueado');
  },
  setItem: () => {
    throw new Error('bloqueado');
  },
};

describe('WEB-589-01..06 aba em que o login abre', () => {
  it('WEB-589-01 o padrão é "Convidado", com a aba dele à esquerda', () => {
    expect(DEFAULT_LOGIN_TAB).toBe('demo_token');
    expect(initialLoginTab(false, memoryStorage())).toBe('demo_token');
    expect(loginTabOrder()).toEqual(['demo_token', 'operator']);
  });

  it('WEB-589-02 link de convite abre em "Convidado" mesmo no navegador do titular', () => {
    const titular = memoryStorage({ [LAST_LOGIN_KIND_KEY]: 'operator' });
    expect(initialLoginTab(true, titular)).toBe('demo_token');
    expect(initialLoginTab(true, titular, 'operator')).toBe('demo_token');
  });

  it('WEB-589-03 o navegador em que o titular já entrou abre em "Titular"', () => {
    const s = memoryStorage();
    rememberOperatorLogin(s);
    expect([...s.data.entries()]).toEqual([[LAST_LOGIN_KIND_KEY, 'operator']]); // só a palavra, nada da pessoa
    expect(initialLoginTab(false, s)).toBe('operator');
  });

  it('WEB-589-04 valor desconhecido guardado não vira "Titular"', () => {
    for (const lixo of ['', 'OPERATOR', 'guest', '1', '<script>']) {
      expect(initialLoginTab(false, memoryStorage({ [LAST_LOGIN_KIND_KEY]: lixo }))).toBe('demo_token');
    }
  });

  it('WEB-589-05 armazenamento bloqueado ou ausente nunca derruba a tela de login', () => {
    expect(initialLoginTab(false, brokenStorage)).toBe('demo_token');
    expect(initialLoginTab(false, null)).toBe('demo_token');
    expect(() => rememberOperatorLogin(brokenStorage)).not.toThrow();
    expect(() => rememberOperatorLogin(null)).not.toThrow();
  });

  it('WEB-589-06 voltar ao de antes é trocar uma palavra: abre em "Titular" e a aba dele vem primeiro', () => {
    expect(initialLoginTab(false, memoryStorage(), 'operator')).toBe('operator');
    expect(loginTabOrder('operator')).toEqual(['operator', 'demo_token']);
    expect(initialLoginTab(true, memoryStorage(), 'operator')).toBe('demo_token'); // convite continua valendo
  });
});
