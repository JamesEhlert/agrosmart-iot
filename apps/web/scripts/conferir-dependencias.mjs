/**
 * scripts/conferir-dependencias.mjs — PUB-DEPS-01 (23/12/2026) — as dependências instaladas batem com o
 * `package-lock.json`?
 *
 * Por que existe: a web 5.87.0 trouxe uma dependência de desenvolvimento nova (`jsdom`). No computador de
 * quem publica, a pasta `node_modules` era a de antes; o teste que precisa do `jsdom` nem começou
 * ("Failed to start forks worker") e a publicação parou. Quem roda os testes fora do CI precisa saber,
 * ANTES dos testes, que falta um `npm ci`.
 *
 * O que confere: cada dependência DIRETA do `package.json` (`dependencies` e `devDependencies`) tem de
 * estar em `node_modules` na versão exata que o `package-lock.json` manda. Só as diretas, de propósito:
 * elas sempre são instaladas em qualquer sistema (pacote opcional de outro sistema operacional não entra
 * na conta), então a conferência nunca acusa problema que não existe.
 *
 *   node scripts/conferir-dependencias.mjs [pasta do site]
 *   código 0 = em dia | 3 = rode `npm ci` (a lista sai na tela) | 2 = não deu para conferir
 *
 * Não instala nada, não acessa a rede e só lê arquivos da pasta do site.
 */
import { existsSync, readFileSync } from 'node:fs';
import { join, resolve } from 'node:path';
import { fileURLToPath } from 'node:url';

function readJson(path) {
  return JSON.parse(readFileSync(path, 'utf8').replace(/^\uFEFF/, ''));
}

/**
 * Devolve a lista de diferenças (vazia = em dia). Cada item: `{ name, expected, installed }`, com
 * `installed` nulo quando o pacote não está em `node_modules`.
 */
export function conferirDependencias(webDir) {
  const pkg = readJson(join(webDir, 'package.json'));
  const lock = readJson(join(webDir, 'package-lock.json'));
  const packages = lock && typeof lock.packages === 'object' && lock.packages ? lock.packages : null;
  if (!packages) throw new Error('package-lock.json sem a lista "packages" (formato antigo do npm)');

  const diretas = [...Object.keys(pkg.dependencies ?? {}), ...Object.keys(pkg.devDependencies ?? {})];
  const diferencas = [];
  for (const name of [...new Set(diretas)].sort()) {
    const entry = packages[`node_modules/${name}`];
    const expected = entry && typeof entry.version === 'string' ? entry.version : null;
    if (!expected) {
      // O package.json pede um pacote que o package-lock.json não conhece: os dois arquivos discordam.
      diferencas.push({ name, expected: null, installed: null });
      continue;
    }
    const installedPath = join(webDir, 'node_modules', ...name.split('/'), 'package.json');
    let installed = null;
    if (existsSync(installedPath)) {
      try {
        const v = readJson(installedPath).version;
        installed = typeof v === 'string' ? v : null;
      } catch {
        installed = null; // instalação pela metade conta como ausente
      }
    }
    if (installed !== expected) diferencas.push({ name, expected, installed });
  }
  return diferencas;
}

export function descrever(diferenca) {
  if (diferenca.expected === null) return `FORA DO LOCK ${diferenca.name} (package.json e package-lock.json discordam)`;
  if (diferenca.installed === null) return `FALTA ${diferenca.name}@${diferenca.expected}`;
  return `VERSAO ${diferenca.name}: instalado ${diferenca.installed}, esperado ${diferenca.expected}`;
}

function main() {
  const webDir = resolve(process.argv[2] ?? join(fileURLToPath(new URL('.', import.meta.url)), '..'));
  let diferencas;
  try {
    diferencas = conferirDependencias(webDir);
  } catch (err) {
    console.log(`ERRO: nao deu para conferir as dependencias: ${err instanceof Error ? err.message : String(err)}`);
    process.exit(2);
  }
  if (diferencas.length === 0) {
    console.log('OK: dependencias instaladas iguais ao package-lock.json');
    return;
  }
  for (const d of diferencas) console.log(descrever(d));
  console.log(`${diferencas.length} dependencia(s) diferente(s) do package-lock.json: rode "npm ci" na pasta do site.`);
  process.exit(3);
}

if (process.argv[1] && resolve(process.argv[1]) === fileURLToPath(import.meta.url)) main();
