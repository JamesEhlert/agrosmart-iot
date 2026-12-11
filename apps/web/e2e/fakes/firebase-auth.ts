/**
 * TA-06 (web 5.81.0): `firebase/auth` de mentira para o teste de ponta a ponta.
 *
 * O teste escolhe o papel inicial em `window.__E2E__.role`:
 *   - 'public'  → ninguém logado (tela de login);
 *   - 'owner'   → titular de exemplo;
 *   - 'guest'   → convidado de exemplo.
 * `signInWithCustomToken` (resgate do passe) vira convidado; `signOut` volta para 'public'.
 * Nenhum dado real: UIDs, e-mail e sessão são de exemplo.
 */
type Role = 'public' | 'owner' | 'guest';
type E2EWindow = { __E2E__?: { role?: Role; deviceId?: string } };
type Listener = (user: unknown) => void;

const w = () => window as unknown as E2EWindow;
const listeners = new Set<Listener>();

function currentRole(): Role {
  return w().__E2E__?.role ?? 'public';
}

function makeUser(): Record<string, unknown> | null {
  const role = currentRole();
  if (role === 'public') return null;
  const guest = role === 'guest';
  const claims = guest
    ? { is_demo: true, demo_sid: 'sessao-e2e', demo_device_id: w().__E2E__?.deviceId }
    : {};
  return {
    uid: guest ? 'convidado-exemplo' : 'titular-exemplo',
    email: guest ? null : 'titular@example.com',
    displayName: guest ? 'Convidado' : 'Titular Exemplo',
    photoURL: null,
    isAnonymous: false,
    providerData: guest ? [] : [{ providerId: 'google.com' }],
    getIdTokenResult: async () => ({ claims, token: 'token-e2e' }),
    getIdToken: async () => 'token-e2e',
    delete: async () => {},
  };
}

function setRole(role: Role): void {
  const state = (w().__E2E__ ||= {});
  state.role = role;
  const user = makeUser();
  for (const fn of listeners) setTimeout(() => fn(user), 0);
}

function subscribe(cb: Listener): () => void {
  listeners.add(cb);
  setTimeout(() => cb(makeUser()), 0);
  return () => listeners.delete(cb);
}

export function getAuth() {
  return {
    get currentUser() {
      return makeUser();
    },
    signOut: async () => setRole('public'),
  };
}
export class GoogleAuthProvider {
  setCustomParameters(): void {}
}
export function onIdTokenChanged(_auth: unknown, cb: Listener) {
  return subscribe(cb);
}
export function onAuthStateChanged(_auth: unknown, cb: Listener) {
  return subscribe(cb);
}
export async function signInWithPopup() {
  setRole('owner');
  return { user: makeUser() };
}
export async function signInWithCustomToken() {
  setRole('guest');
  return { user: makeUser() };
}
export async function signOut() {
  setRole('public');
}
export function getAdditionalUserInfo() {
  return { isNewUser: false };
}
