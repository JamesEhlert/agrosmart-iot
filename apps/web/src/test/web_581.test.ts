/**
 * web 5.81.0 — TA-06: guardas do teste de ponta a ponta (Playwright).
 * O teste em si roda com `npm run test:e2e` (6º check do PR e CI do público); aqui o vitest confere
 * que ele continua isolado da produção e ligado no CI.
 */
import { readdirSync, readFileSync } from 'node:fs';
import { resolve } from 'node:path';
import { describe, expect, it } from 'vitest';
import { readPublicWebWorkflow } from './repoFiles';

const WEB = resolve(__dirname, '..', '..');
const read = (rel: string) => readFileSync(resolve(WEB, rel), 'utf8').replace(/\r\n/g, '\n');

describe('web 5.81.0 — teste de ponta a ponta (TA-06)', () => {
  it('WEB-581-01 o Playwright sobe o site pela configuração de teste e só no localhost', () => {
    const cfg = read('playwright.config.ts');
    expect(cfg).toContain("command: 'npx vite --config e2e/vite.e2e.config.ts'");
    expect(cfg).toContain("baseURL: 'http://localhost:5199'");
    expect(cfg).toMatch(/testMatch: \/\.\*\\\.e2e\\\.ts\$\//);
    expect(cfg).toContain("name: 'celular'");
    expect(cfg).toContain("trace: 'off'");
  });

  it('WEB-581-02 o build de produção nunca enxerga o Firebase de mentira', () => {
    expect(read('vite.config.ts')).not.toMatch(/e2e|fakes/);
    const e2eCfg = read('e2e/vite.e2e.config.ts');
    for (const m of ['app', 'auth', 'firestore']) {
      expect(e2eCfg).toContain(`find: /^firebase\\/${m}$/, replacement: fake('firebase-${m}')`);
    }
    // nenhum arquivo do site importa algo de e2e/
    const culpados: string[] = [];
    for (const f of readdirSync(resolve(WEB, 'src'), { recursive: true }) as string[]) {
      if (!/\.tsx?$/.test(f) || /[\\/]test[\\/]|\.test\.tsx?$/.test(f)) continue;
      if (/from ['"][./]*e2e\//.test(read(`src/${f}`))) culpados.push(f);
    }
    expect(culpados).toEqual([]);
  });

  it('WEB-581-03 a API do teste não existe de verdade e todo pedido para fora é barrado e conferido', () => {
    expect(read('e2e/fixtures.ts')).toContain("export const FAKE_API = 'http://api.e2e.invalid';");
    const spec = read('e2e/demo-convidado.e2e.ts');
    expect(spec).toContain("if (url.startsWith('http://localhost:5199')) return route.continue();");
    expect(spec).toContain('st.external.push(url);');
    expect(spec).toContain('return route.abort();');
    // cada cenário termina conferindo que nada saiu para um endereço real
    const cenarios = spec.match(/^test\(/gm)?.length ?? 0;
    const conferencias = spec.match(/expect\(st\.external[^)]*\)\.toEqual\(\[\]\)/g)?.length ?? 0;
    expect(cenarios).toBeGreaterThanOrEqual(4);
    expect(conferencias).toBe(cenarios);
  });

  it('WEB-581-04 a demo do convidado cobre entrar, ligar, confirmar e desligar', () => {
    const spec = read('e2e/demo-convidado.e2e.ts');
    for (const passo of [
      "fill('AGRO-TEST-ABCD')",
      "getByRole('button', { name: '30 s' })",
      'expect(on.duration).toBe(30);',
      'await stationAcks(page, st, on);',
      '/Rega confirmada pela estação às',
      "getByRole('button', { name: 'Parar irrigação' })",
      'expect(off.duration).toBe(0);',
    ]) {
      expect(spec).toContain(passo);
    }
    // WEB-59: a frase do servidor no 429 do display
    expect(spec).toMatch(/status: 429[\s\S]*await expect\(page\.getByText\(msg\)\)\.toBeVisible\(\);/);
  });

  it('WEB-581-05 os dados do teste são de exemplo (sem e-mail, local ou coordenada reais)', () => {
    const dados = ['e2e/fixtures.ts', 'e2e/fakes/firebase-auth.ts', 'e2e/demo-convidado.e2e.ts'].map(read).join('\n');
    const emails = dados.match(/[\w.+-]+@[\w-]+(\.[\w-]+)+/g) ?? [];
    expect(emails.every((e) => e.endsWith('@example.com'))).toBe(true);
    const coords = dados.match(/-?\d{1,2}\.\d{3,}/g) ?? [];
    expect(coords.every((c) => ['-12.3456', '-45.6789'].includes(c))).toBe(true);
  });

  it('WEB-581-06 o CI do público roda o teste de ponta a ponta depois do build', () => {
    const wf = readPublicWebWorkflow();
    expect(wf).toContain('npx playwright install --with-deps chromium');
    expect(wf).toContain('npx playwright test');
    expect(wf.indexOf('npm run build')).toBeLessThan(wf.indexOf('npx playwright test'));
  });

  it('WEB-581-07 o Playwright é o mesmo em todo lugar (versão exata no package.json)', () => {
    const pkg = JSON.parse(read('package.json')) as { devDependencies: Record<string, string>; scripts: Record<string, string> };
    expect(pkg.devDependencies['@playwright/test']).toMatch(/^\d+\.\d+\.\d+$/);
    expect(pkg.scripts['test:e2e']).toBe('playwright test');
  });
});
