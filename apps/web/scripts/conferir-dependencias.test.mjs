/**
 * PUB-DEPS-01 (TA-60): a conferência das dependências acusa o caso real de 23/12/2026 (web 5.87.0: o
 * `jsdom` entrou no `package-lock.json` e não estava instalado no computador de quem publica) e não
 * acusa problema que não existe. Cada teste monta uma pasta de site de mentira num diretório temporário.
 */
import { spawnSync } from 'node:child_process';
import { mkdirSync, mkdtempSync, rmSync, writeFileSync } from 'node:fs';
import { tmpdir } from 'node:os';
import { dirname, join } from 'node:path';
import { fileURLToPath } from 'node:url';
import { afterEach, describe, expect, it } from 'vitest';
import { conferirDependencias, descrever } from './conferir-dependencias.mjs';

const SCRIPT = join(dirname(fileURLToPath(import.meta.url)), 'conferir-dependencias.mjs');
const criadas = [];

/** Monta `package.json`, `package-lock.json` e `node_modules` de exemplo. */
function site({ deps = {}, devDeps = {}, lock = {}, instalados = {} }) {
  const dir = mkdtempSync(join(tmpdir(), 'deps-site-'));
  criadas.push(dir);
  writeFileSync(join(dir, 'package.json'), JSON.stringify({ name: 'exemplo', dependencies: deps, devDependencies: devDeps }));
  const packages = { '': { name: 'exemplo' } };
  for (const [name, entry] of Object.entries(lock)) {
    packages[`node_modules/${name}`] = typeof entry === 'string' ? { version: entry } : entry;
  }
  writeFileSync(join(dir, 'package-lock.json'), JSON.stringify({ lockfileVersion: 3, packages }));
  for (const [name, version] of Object.entries(instalados)) {
    const p = join(dir, 'node_modules', ...name.split('/'));
    mkdirSync(p, { recursive: true });
    writeFileSync(join(p, 'package.json'), version === null ? '{ quebrado' : JSON.stringify({ name, version }));
  }
  return dir;
}

afterEach(() => {
  while (criadas.length) rmSync(criadas.pop(), { recursive: true, force: true });
});

describe('PUB-DEPS-01 dependências instaladas x package-lock.json', () => {
  it('PUB-DEPS-01-01 tudo instalado na versão certa: nenhuma diferença', () => {
    const dir = site({
      deps: { react: '^18.3.1' },
      devDeps: { vitest: '^5.1.0', '@scope/pacote': '^1.0.0' },
      lock: { react: '18.3.1', vitest: '5.1.1', '@scope/pacote': '1.2.3' },
      instalados: { react: '18.3.1', vitest: '5.1.1', '@scope/pacote': '1.2.3' },
    });
    expect(conferirDependencias(dir)).toEqual([]);
  });

  it('PUB-DEPS-01-02 o caso real: dependência nova no lock e ausente em node_modules', () => {
    const dir = site({
      devDeps: { jsdom: '^26.1.0', vitest: '^5.1.0' },
      lock: { jsdom: '26.1.0', vitest: '5.1.1' },
      instalados: { vitest: '5.1.1' },
    });
    const dif = conferirDependencias(dir);
    expect(dif).toEqual([{ name: 'jsdom', expected: '26.1.0', installed: null }]);
    expect(descrever(dif[0])).toBe('FALTA jsdom@26.1.0');
  });

  it('PUB-DEPS-01-03 versão instalada diferente da do lock (atualização de dependência)', () => {
    const dir = site({ deps: { zod: '^4.6.7' }, lock: { zod: '4.6.7' }, instalados: { zod: '4.5.0' } });
    const dif = conferirDependencias(dir);
    expect(dif).toEqual([{ name: 'zod', expected: '4.6.7', installed: '4.5.0' }]);
    expect(descrever(dif[0])).toBe('VERSAO zod: instalado 4.5.0, esperado 4.6.7');
  });

  it('PUB-DEPS-01-04 pacote opcional de outro sistema e dependência indireta não entram na conta', () => {
    const dir = site({
      devDeps: { vite: '^6.4.6' },
      lock: {
        vite: '6.4.6',
        '@esbuild/linux-x64': { version: '0.25.0', optional: true, os: ['linux'] },
        'so-indireta': '1.0.0',
      },
      instalados: { vite: '6.4.6' },
    });
    expect(conferirDependencias(dir)).toEqual([]);
  });

  it('PUB-DEPS-01-05 instalação pela metade (package.json do pacote ilegível) conta como ausente', () => {
    const dir = site({ deps: { react: '^18.3.1' }, lock: { react: '18.3.1' }, instalados: { react: null } });
    expect(conferirDependencias(dir)).toEqual([{ name: 'react', expected: '18.3.1', installed: null }]);
  });

  it('PUB-DEPS-01-06 package.json pede o que o lock não conhece: os arquivos discordam', () => {
    const dir = site({ deps: { novo: '^1.0.0' }, lock: {}, instalados: {} });
    const dif = conferirDependencias(dir);
    expect(dif).toEqual([{ name: 'novo', expected: null, installed: null }]);
    expect(descrever(dif[0])).toContain('FORA DO LOCK novo');
  });

  it('PUB-DEPS-01-07 pela linha de comando: código 0 em dia, 3 com diferença, 2 sem os arquivos', () => {
    const emDia = site({ deps: { a: '^1.0.0' }, lock: { a: '1.0.0' }, instalados: { a: '1.0.0' } });
    const ok = spawnSync(process.execPath, [SCRIPT, emDia], { encoding: 'utf8' });
    expect(ok.status).toBe(0);
    expect(ok.stdout).toContain('OK:');

    const faltando = site({ deps: { a: '^1.0.0' }, lock: { a: '1.0.0' }, instalados: {} });
    const ruim = spawnSync(process.execPath, [SCRIPT, faltando], { encoding: 'utf8' });
    expect(ruim.status).toBe(3);
    expect(ruim.stdout).toContain('FALTA a@1.0.0');
    expect(ruim.stdout).toContain('npm ci');

    const vazio = mkdtempSync(join(tmpdir(), 'deps-vazio-'));
    criadas.push(vazio);
    const erro = spawnSync(process.execPath, [SCRIPT, vazio], { encoding: 'utf8' });
    expect(erro.status).toBe(2);
    expect(erro.stdout).toContain('ERRO:');
  });

  it('PUB-DEPS-01-08 o site de verdade está em dia (o próprio teste só roda depois de um npm ci)', () => {
    const webDir = join(dirname(fileURLToPath(import.meta.url)), '..');
    expect(conferirDependencias(webDir)).toEqual([]);
  });
});
