/**
 * web 5.89.0 (WEB-PERF-03): conferir o titular continua seguro com o Firestore sob demanda.
 * O que importa: se a biblioteca não vier, o resultado é "indisponível" (a tela oferece tentar de
 * novo) e NUNCA "titular"; convidado e conta sem Google nem chegam a pedir o Firestore.
 */
import { beforeEach, describe, expect, it, vi } from 'vitest';

const h = vi.hoisted(() => ({
  loadFirestore: vi.fn(),
  getDocFromServer: vi.fn(),
}));

vi.mock('../shared/config/firebase', () => ({ firebaseAuth: {}, googleAuthProvider: {} }));
vi.mock('../shared/config/firestoreOnDemand', () => ({ loadFirestore: h.loadFirestore }));
vi.mock('firebase/auth', () => ({
  getAdditionalUserInfo: vi.fn(),
  signInWithCustomToken: vi.fn(),
  signInWithPopup: vi.fn(),
  signOut: vi.fn(),
}));

import { verifyOperatorAccess } from '../features/auth/api/authService';

type FakeUser = Parameters<typeof verifyOperatorAccess>[0];
function user(opts: { demo?: boolean; google?: boolean; tokenFails?: boolean } = {}): FakeUser {
  return {
    uid: 'uid-de-teste',
    providerData: opts.google === false ? [] : [{ providerId: 'google.com' }],
    getIdTokenResult: async () => {
      if (opts.tokenFails) throw new Error('rede');
      return { claims: opts.demo ? { is_demo: true } : {} };
    },
  } as unknown as FakeUser;
}
const kit = () => ({
  firestoreDb: { fake: 'db' },
  doc: (_db: unknown, ...path: string[]) => ({ path: path.join('/') }),
  getDocFromServer: h.getDocFromServer,
});

beforeEach(() => {
  h.loadFirestore.mockReset();
  h.getDocFromServer.mockReset();
});

describe('WEB-589-20 conferência do titular com o Firestore sob demanda', () => {
  it('WEB-589-20a leitura permitida pelas regras = titular, lendo só users/{uid} do servidor', async () => {
    h.loadFirestore.mockResolvedValue(kit());
    h.getDocFromServer.mockResolvedValue({ exists: () => true });
    await expect(verifyOperatorAccess(user())).resolves.toBe('operator');
    expect(h.getDocFromServer).toHaveBeenCalledTimes(1);
    expect(h.getDocFromServer.mock.calls[0][0]).toEqual({ path: 'users/uid-de-teste' });
  });

  it('WEB-589-20b leitura negada pelas regras = negado', async () => {
    h.loadFirestore.mockResolvedValue(kit());
    h.getDocFromServer.mockRejectedValue(Object.assign(new Error('x'), { code: 'permission-denied' }));
    await expect(verifyOperatorAccess(user())).resolves.toBe('denied');
  });

  it('WEB-589-20c a biblioteca do Firestore não veio (rede caiu): indisponível, nunca titular', async () => {
    h.loadFirestore.mockRejectedValue(new TypeError('Failed to fetch dynamically imported module'));
    await expect(verifyOperatorAccess(user())).resolves.toBe('unavailable');
    expect(h.getDocFromServer).not.toHaveBeenCalled();
  });

  it('WEB-589-20d erro transitório do banco = indisponível', async () => {
    h.loadFirestore.mockResolvedValue(kit());
    h.getDocFromServer.mockRejectedValue(Object.assign(new Error('offline'), { code: 'unavailable' }));
    await expect(verifyOperatorAccess(user())).resolves.toBe('unavailable');
  });

  it('WEB-589-20e convidado e conta sem Google são negados sem baixar o Firestore', async () => {
    await expect(verifyOperatorAccess(user({ demo: true }))).resolves.toBe('denied');
    await expect(verifyOperatorAccess(user({ google: false }))).resolves.toBe('denied');
    expect(h.loadFirestore).not.toHaveBeenCalled();
  });

  it('WEB-589-20f sem conseguir ler o token: indisponível, sem baixar nada', async () => {
    await expect(verifyOperatorAccess(user({ tokenFails: true }))).resolves.toBe('unavailable');
    expect(h.loadFirestore).not.toHaveBeenCalled();
  });
});
