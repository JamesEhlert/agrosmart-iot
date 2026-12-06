/**
 * Testes da 5.59.0: App Check fora do site (decisão do titular em 2026-12-01).
 * Substituem os antigos appcheck_2c/appcheck_4a (que testavam o código removido) e mantêm
 * as garantias que continuam valendo: Authorization em toda chamada à AWS, resgate do passe
 * sem Authorization e CSP sem afrouxar.
 */
import { readdirSync, readFileSync, statSync } from 'node:fs';
import { join, resolve } from 'node:path';
import { afterEach, describe, expect, it, vi } from 'vitest';

const authMocks = vi.hoisted(() => ({ signInWithCustomToken: vi.fn() }));
vi.mock('firebase/auth', async (importOriginal) => {
  const actual = await importOriginal<typeof import('firebase/auth')>();
  return { ...actual, signInWithCustomToken: (...a: unknown[]) => authMocks.signInWithCustomToken(...a) };
});

import { awsAuthenticatedFetch } from '../shared/api/httpClient';
import { EnvConfig } from '../shared/config/env';
import { firebaseAuth } from '../shared/config/firebase';
import { claimDemoPassAndLogin } from '../features/auth/api/authService';

function setUser() {
  Object.defineProperty(firebaseAuth, 'currentUser', {
    get: () => ({ uid: 'user-james-1', getIdToken: vi.fn().mockResolvedValue('jwt-id-token') }),
    configurable: true,
  });
}
const lower = (h: unknown) => Object.keys((h ?? {}) as Record<string, string>).map((k) => k.toLowerCase());

function walk(dir: string): string[] {
  return readdirSync(dir).flatMap((n) => {
    const p = join(dir, n);
    return statSync(p).isDirectory() ? walk(p) : [p];
  });
}

describe('WEB-559 App Check fora do site', () => {
  afterEach(() => {
    vi.restoreAllMocks();
    Object.defineProperty(firebaseAuth, 'currentUser', { get: () => null, configurable: true });
  });

  it('WEB-559-01 chamada à AWS leva Authorization e nenhum cabeçalho do App Check', async () => {
    setUser();
    const fetchSpy = vi.spyOn(globalThis, 'fetch').mockResolvedValueOnce(new Response('{"ok":true}', { status: 200 }));
    await awsAuthenticatedFetch(EnvConfig.aws.commandEndpoint, { method: 'POST', body: { device_id: 'ESP32-X' } });
    const h = (fetchSpy.mock.calls[0][1]?.headers ?? {}) as Record<string, string>;
    expect(h.Authorization).toBe('Bearer jwt-id-token');
    expect(lower(h)).not.toContain('x-firebase-appcheck');
  });

  it('WEB-559-02 resgate do passe: sem Authorization e sem App Check', async () => {
    const user = { uid: 'demo-uid-1', getIdToken: vi.fn().mockResolvedValue('x') };
    authMocks.signInWithCustomToken.mockResolvedValueOnce({ user });
    const fetchSpy = vi.spyOn(globalThis, 'fetch').mockResolvedValueOnce(
      new Response(JSON.stringify({ ok: true, custom_token: 'ct', demo_session_id: 'dsid-001122334455' }), { status: 200 }),
    );
    await claimDemoPassAndLogin('AGRO-7K9M-X4P2', 'ESP32-AgroSmart-Station-V5');
    const keys = lower(fetchSpy.mock.calls[0][1]?.headers);
    expect(keys).not.toContain('authorization');
    expect(keys).not.toContain('x-firebase-appcheck');
  });

  it('WEB-559-03 nenhum arquivo do site importa o App Check (testes fora)', () => {
    const root = resolve(__dirname, '..');
    const files = walk(root).filter((p) => /\.(ts|tsx)$/.test(p) && !p.includes(`${join('src', 'test')}`));
    for (const f of files) {
      const code = readFileSync(f, 'utf8').replace(/\/\*[\s\S]*?\*\//g, '').replace(/^\s*\/\/.*$/gm, '');
      expect(code, f).not.toMatch(/firebase\/app-check|initializeAppCheck|getAppCheckHeaders|grecaptcha/);
    }
    expect(EnvConfig as Record<string, unknown>).not.toHaveProperty('appCheck');
  });

  it('WEB-559-04 CSP do Hosting sem reCAPTCHA e sem afrouxar o resto', () => {
    const cfg = JSON.parse(readFileSync(resolve(__dirname, '../../firebase.json'), 'utf8'));
    const csp: string = cfg.hosting.headers[0].headers.find((h: { key: string }) => h.key === 'Content-Security-Policy').value;
    const dir = (n: string) => csp.split(';').map((s) => s.trim()).find((s) => s.startsWith(n + ' ')) ?? '';
    expect(csp).not.toMatch(/recaptcha/i);
    expect(dir('connect-src')).toContain('https://*.googleapis.com');
    expect(dir('frame-src')).toContain('https://accounts.google.com');
    expect(csp).toContain("frame-ancestors 'none'");
    expect(csp).toContain("object-src 'none'");
    expect(csp).not.toContain("'unsafe-eval'");
    expect(dir('script-src')).not.toContain("'unsafe-inline'");
  });

  it('WEB-559-05 o registro de diagnóstico continua escondendo um eventual token antigo', () => {
    const d = readFileSync(resolve(__dirname, '../shared/lib/diagnostics.ts'), 'utf8');
    expect(d).toContain("'x-firebase-appcheck'");
  });

  it('WEB-559-06 versão 5.59.0', () => {
    expect(JSON.parse(readFileSync(resolve(__dirname, '../../package.json'), 'utf8')).version).toMatch(/^5\.(59|[6-9]\d)\.\d+$/);
  });
});
