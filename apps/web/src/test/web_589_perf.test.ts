/**
 * web 5.89.0 (WEB-PERF-03): a tela de login e a página Sobre pública não baixam o Firestore
 * nem a moldura da área logada. Os testes exercitam as funções de verdade; o WEB-589-10 percorre
 * as importações do código (é uma regra sobre a ESTRUTURA, não sobre texto de tela).
 */
import { afterEach, describe, expect, it, vi } from 'vitest';
import { existsSync, mkdirSync, mkdtempSync, readFileSync, writeFileSync } from 'node:fs';
import { randomBytes } from 'node:crypto';
import { tmpdir } from 'node:os';
import { dirname, join, normalize, resolve } from 'node:path';
import { lazyModule, shouldReloadForChunkError } from '../shared/lib/lazyModule';
import {
  HAD_SESSION_KEY,
  forgetHadSession,
  hadSession,
  rememberHadSession,
  warmUpFirestore,
  warmUpFirestoreIfReturning,
  warmUpFirestoreWhenIdle,
} from '../shared/config/firestoreOnDemand';
// @ts-expect-error módulo .mjs sem tipos
import { AFTER_LOGIN_ONLY, BUDGET_KB, analyze, staticClosure } from '../../scripts/check-budget.mjs';

const SRC = resolve(__dirname, '..');

/** Importações ESTÁTICAS de um arquivo (ignora `import type`, comentários de bloco e `import()`). */
function staticImports(file: string): string[] {
  const text = readFileSync(file, 'utf8').replace(/\/\*[\s\S]*?\*\//g, '');
  const re = /^\s*(?:import|export)\s+(?!type\b)(?:[^'";]*?\sfrom\s+)?['"]([^'"]+)['"]/gm;
  return [...text.matchAll(re)].map((m) => m[1]);
}
function resolveLocal(from: string, spec: string): string | null {
  if (!spec.startsWith('.')) return null;
  const base = normalize(join(dirname(from), spec));
  for (const c of [`${base}.ts`, `${base}.tsx`, join(base, 'index.ts'), join(base, 'index.tsx')]) if (existsSync(c)) return c;
  return null;
}
/** Tudo o que a página carrega junto com `main.tsx`, sem contar o que vem por `import()`. */
function firstScreenGraph(): { files: string[]; packages: Set<string> } {
  const seen = new Set<string>();
  const packages = new Set<string>();
  const stack = [join(SRC, 'main.tsx')];
  while (stack.length) {
    const f = stack.pop()!;
    if (seen.has(f)) continue;
    seen.add(f);
    for (const spec of staticImports(f)) {
      const local = resolveLocal(f, spec);
      if (local) stack.push(local);
      else if (!spec.startsWith('.')) packages.add(spec);
    }
  }
  return { files: [...seen].map((f) => f.slice(SRC.length + 1).replace(/\\/g, '/')), packages };
}

function memoryStorage(initial: Record<string, string> = {}) {
  const data = new Map(Object.entries(initial));
  return {
    data,
    getItem: (k: string) => data.get(k) ?? null,
    setItem: (k: string, v: string) => void data.set(k, v),
    removeItem: (k: string) => void data.delete(k),
  } as unknown as Storage & { data: Map<string, string> };
}
const brokenStorage = {
  getItem: () => { throw new Error('bloqueado'); },
  setItem: () => { throw new Error('bloqueado'); },
  removeItem: () => { throw new Error('bloqueado'); },
} as unknown as Storage;

afterEach(() => {
  vi.useRealTimers();
  vi.unstubAllGlobals();
});

describe('WEB-589-10 a primeira tela não carrega o que é só da área logada', () => {
  const graph = firstScreenGraph();

  it('WEB-589-10a nenhum arquivo da primeira tela importa o Firestore', () => {
    expect([...graph.packages].filter((p) => p === 'firebase/firestore' || p.startsWith('@firebase/firestore'))).toEqual([]);
    // o login continua precisando do Auth: a guarda não é "nada de Firebase"
    expect(graph.packages.has('firebase/auth')).toBe(true);
  });

  it('WEB-589-10b a moldura logada, os repositórios e a instância do banco ficam fora', () => {
    const proibidos = graph.files.filter((f) =>
      /^(app\/layouts\/AppShell|shared\/config\/firestore(Kit)?\.ts|shared\/lib\/realtimeProbe|features\/[^/]+\/api\/[^/]*Repository|features\/irrigation\/api\/commandApi)/.test(f),
    );
    expect(proibidos).toEqual([]);
    // sanidade do próprio percurso: ele enxerga a sessão, o login e a porta sob demanda
    for (const f of ['app/providers/AppProviders.tsx', 'pages/LoginPage.tsx', 'features/auth/api/authService.ts', 'shared/config/firestoreOnDemand.ts', 'shared/config/firebase.ts']) {
      expect(graph.files).toContain(f);
    }
  });

  it('WEB-589-10c a página Sobre pública vem sob demanda e não adianta o Firestore', () => {
    expect(graph.files).not.toContain('pages/PublicAboutPage.tsx');
    const sobre = readFileSync(join(SRC, 'pages/PublicAboutPage.tsx'), 'utf8');
    expect(sobre).not.toMatch(/firestoreOnDemand|firebase\/firestore/);
  });
});

describe('WEB-589-11 carregador sob demanda', () => {
  it('WEB-589-11a carrega uma vez e reaproveita a mesma promessa', async () => {
    const load = vi.fn(async () => ({ ok: true }));
    const get = lazyModule(load);
    const [a, b] = await Promise.all([get(), get()]);
    expect(a).toBe(b);
    await get();
    expect(load).toHaveBeenCalledTimes(1);
  });

  it('WEB-589-11b uma falha não fica guardada: a próxima chamada tenta de novo', async () => {
    let n = 0;
    const get = lazyModule(async () => {
      n += 1;
      if (n === 1) throw new TypeError('Failed to fetch dynamically imported module');
      return 'veio';
    });
    await expect(get()).rejects.toThrow(/Failed to fetch/);
    await expect(get()).resolves.toBe('veio');
    expect(n).toBe(2);
  });

  it('WEB-589-11c a regra da recarga única continua a mesma depois de mudar de arquivo', () => {
    const err = new TypeError('Failed to fetch dynamically imported module: /assets/x.js');
    expect(shouldReloadForChunkError(err, 100_000, null)).toBe(true);
    expect(shouldReloadForChunkError(err, 100_000, 90_000)).toBe(false); // recarregou há 10 s
    expect(shouldReloadForChunkError(new Error('permission-denied'), 100_000, null)).toBe(false);
  });
});

describe('WEB-589-12 adiantar o Firestore só para quem já teve sessão', () => {
  it('WEB-589-12a a marca guarda só "1" e some quando a sessão acaba', () => {
    const s = memoryStorage();
    expect(hadSession(s)).toBe(false);
    rememberHadSession(s);
    expect([...s.data.entries()]).toEqual([[HAD_SESSION_KEY, '1']]);
    expect(hadSession(s)).toBe(true);
    forgetHadSession(s);
    expect(s.data.size).toBe(0);
    expect(hadSession(s)).toBe(false);
  });

  it('WEB-589-12b visitante não baixa nada na abertura; quem volta baixa', () => {
    const load = vi.fn(async () => undefined);
    expect(warmUpFirestoreIfReturning(memoryStorage(), load)).toBe(false);
    expect(load).not.toHaveBeenCalled();
    expect(warmUpFirestoreIfReturning(memoryStorage({ [HAD_SESSION_KEY]: '1' }), load)).toBe(true);
    expect(load).toHaveBeenCalledTimes(1);
    // valor estranho não conta como sessão
    expect(warmUpFirestoreIfReturning(memoryStorage({ [HAD_SESSION_KEY]: 'true' }), load)).toBe(false);
  });

  it('WEB-589-12c armazenamento bloqueado ou ausente nunca derruba a página', () => {
    const load = vi.fn(async () => undefined);
    expect(() => rememberHadSession(brokenStorage)).not.toThrow();
    expect(() => forgetHadSession(brokenStorage)).not.toThrow();
    expect(hadSession(brokenStorage)).toBe(false);
    expect(warmUpFirestoreIfReturning(brokenStorage, load)).toBe(false);
    expect(warmUpFirestoreIfReturning(null, load)).toBe(false);
    expect(load).not.toHaveBeenCalled();
  });

  it('WEB-589-12d o adiantamento que falha não vira erro solto', async () => {
    const unhandled = vi.fn();
    process.on('unhandledRejection', unhandled);
    warmUpFirestore(async () => { throw new Error('rede caiu'); });
    await new Promise((r) => setTimeout(r, 10));
    process.off('unhandledRejection', unhandled);
    expect(unhandled).not.toHaveBeenCalled();
  });
});

describe('WEB-589-13 adiantar na tela de login só depois da primeira pintura', () => {
  it('WEB-589-13a sem requestIdleCallback (Safari): espera o atraso e pode ser cancelado', () => {
    vi.useFakeTimers();
    vi.stubGlobal('requestIdleCallback', undefined);
    const load = vi.fn(async () => undefined);
    warmUpFirestoreWhenIdle(load, 2500);
    vi.advanceTimersByTime(2499);
    expect(load).not.toHaveBeenCalled();
    vi.advanceTimersByTime(1);
    expect(load).toHaveBeenCalledTimes(1);

    const cancel = warmUpFirestoreWhenIdle(load, 2500);
    cancel(); // saiu da tela de login antes do tempo
    vi.advanceTimersByTime(10_000);
    expect(load).toHaveBeenCalledTimes(1);
  });

  it('WEB-589-13b com requestIdleCallback: espera o atraso E o navegador ocioso; cancela nas duas fases', () => {
    vi.useFakeTimers();
    const load = vi.fn(async () => undefined);
    const queued: Array<() => void> = [];
    const cancelIdle = vi.fn();
    vi.stubGlobal('requestIdleCallback', (cb: () => void) => { queued.push(cb); return 7; });
    vi.stubGlobal('cancelIdleCallback', cancelIdle);

    const cancel = warmUpFirestoreWhenIdle(load, 2500);
    expect(queued).toHaveLength(0); // nada é pedido ao navegador antes do atraso
    vi.advanceTimersByTime(2500);
    expect(queued).toHaveLength(1);
    expect(load).not.toHaveBeenCalled();
    queued[0]();
    expect(load).toHaveBeenCalledTimes(1);
    cancel();
    expect(cancelIdle).toHaveBeenCalledWith(7);

    // cancelado ainda no atraso: nem chega a pedir o ocioso
    const cancelEarly = warmUpFirestoreWhenIdle(load, 2500);
    cancelEarly();
    vi.advanceTimersByTime(10_000);
    expect(queued).toHaveLength(1);
    expect(load).toHaveBeenCalledTimes(1);
  });
});

describe('WEB-589-14 orçamento de peso conhece a área logada', () => {
  function fakeDist(indexImports: string) {
    const d = mkdtempSync(join(tmpdir(), 'budget589-'));
    mkdirSync(join(d, 'assets'));
    writeFileSync(join(d, 'index.html'), '<script type="module" crossorigin src="/assets/index-a.js"></script><link rel="modulepreload" crossorigin href="/assets/vendor-react-b.js">');
    writeFileSync(join(d, 'assets', 'index-a.js'), `${indexImports}console.log(1)`);
    writeFileSync(join(d, 'assets', 'vendor-react-b.js'), randomBytes(2000));
    writeFileSync(join(d, 'assets', 'shared-c.js'), 'import"./vendor-firestore-f.js";export const x=1');
    writeFileSync(join(d, 'assets', 'AppShell-s.js'), 'import{x}from"./shared-c.js";export const y=x');
    writeFileSync(join(d, 'assets', 'MonitorPage-m.js'), 'import{y}from"./AppShell-s.js";export const z=y');
    writeFileSync(join(d, 'assets', 'vendor-firestore-f.js'), randomBytes(3000));
    writeFileSync(join(d, 'assets', 'index-e.css'), 'a{color:red}');
    return d;
  }

  it('WEB-589-14a build certo: Firestore fora da 1ª tela e dentro da conta do Monitor logado', () => {
    const d = fakeDist('');
    const r = analyze(d);
    expect(r.problems).toEqual([]);
    expect(r.loggedInFiles.sort()).toEqual(['AppShell-s.js', 'MonitorPage-m.js', 'index-a.js', 'shared-c.js', 'vendor-firestore-f.js', 'vendor-react-b.js']);
    expect(r.loggedIn).toBeGreaterThan(r.initial);
    expect(staticClosure(d, ['index-a.js'])).toEqual(['index-a.js']);
  });

  it('WEB-589-14b acusa quando a 1ª tela volta a puxar o Firestore, mesmo por um arquivo no meio', () => {
    const r = analyze(fakeDist('import{x}from"./shared-c.js";'));
    expect(r.problems.join(' ')).toMatch(/1ª tela voltou a baixar.*vendor-firestore-f\.js/);
  });

  it('WEB-589-14c os limites ficaram mais apertados e a lista "só depois do login" cobre os três arquivos', () => {
    expect(BUDGET_KB.initial).toBeLessThanOrEqual(180);
    for (const f of ['vendor-firestore-x.js', 'firestoreKit-x.js', 'AppShell-x.js']) expect(AFTER_LOGIN_ONLY.test(f)).toBe(true);
    for (const f of ['vendor-firebase-x.js', 'vendor-react-x.js', 'index-x.js']) expect(AFTER_LOGIN_ONLY.test(f)).toBe(false);
  });
});

describe('WEB-589-15 medida da primeira tela no registro de diagnóstico', () => {
  const ORIGIN = 'https://site.exemplo';
  const base = {
    pathname: '/login',
    fcpMs: 480.49,
    lcpMs: 702.5,
    cls: 0.01234,
    origin: ORIGIN,
    resources: [
      { name: `${ORIGIN}/assets/index-a.js`, transferSize: 28_672, decodedBodySize: 86_016 },
      { name: `${ORIGIN}/assets/vendor-react-b.js`, transferSize: 0, decodedBodySize: 226_304 }, // veio do cache
      { name: `${ORIGIN}/assets/index-c.css`, transferSize: 17_000, decodedBodySize: 94_000 },
      { name: `${ORIGIN}/fonts/inter-hinted-regular.woff2`, transferSize: 35_588, decodedBodySize: 35_588 },
      { name: 'https://outro.exemplo/x.js', transferSize: 99_999, decodedBodySize: 99_999 },
    ],
  };

  it('WEB-589-15a resume a primeira pintura e o código baixado, contando só os .js do próprio site', async () => {
    const { summarizeFirstScreen } = await import('../shared/lib/perfDiagnostics');
    expect(summarizeFirstScreen(base)).toEqual({
      path: '/login',
      fcp_ms: 480,
      lcp_ms: 703,
      cls: 0.012,
      js_files: 2,
      js_from_cache: 1,
      js_kb_network: 28,
      js_kb_decoded: 305,
    });
  });

  it('WEB-589-15b navegador sem as medidas (Safari não tem LCP): campos nulos, nunca zero inventado', async () => {
    const { summarizeFirstScreen } = await import('../shared/lib/perfDiagnostics');
    const r = summarizeFirstScreen({ ...base, fcpMs: null, lcpMs: null, cls: null, resources: [] });
    expect(r).toMatchObject({ fcp_ms: null, lcp_ms: null, cls: null, js_files: 0, js_from_cache: 0, js_kb_network: 0, js_kb_decoded: 0 });
    expect(summarizeFirstScreen({ ...base, fcpMs: Number.NaN, lcpMs: 0 })).toMatchObject({ fcp_ms: null, lcp_ms: null });
  });

  it('WEB-589-15c grava só o caminho: nada de ?device=, #âncora ou endereço de fora', async () => {
    const { safePath, summarizeFirstScreen } = await import('../shared/lib/perfDiagnostics');
    expect(safePath('/login?device=ABC123&x=1')).toBe('/login');
    expect(safePath('/monitor#agua')).toBe('/monitor');
    expect(safePath('https://fora.exemplo/x')).toBe('/');
    expect(safePath('')).toBe('/');
    expect(safePath(`/${'a'.repeat(300)}`).length).toBe(80);
    const texto = JSON.stringify(summarizeFirstScreen({ ...base, pathname: '/login?device=SEGREDO' }));
    expect(texto).not.toContain('SEGREDO');
    expect(texto).not.toContain('exemplo');
  });
});
