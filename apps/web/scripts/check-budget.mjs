/**
 * scripts/check-budget.mjs — v5.89.0 (era v5.43.0) — orçamento de peso do site.
 * Roda depois do `vite build` e FALHA (código 1) se o site engordar além do limite:
 *   - inicial: o que o navegador baixa antes da 1ª tela (index.html: script + modulepreload).
 *     É o peso da tela de login e da página Sobre pública;
 *   - por página: cada arquivo sob demanda (menos os pacotes grandes conhecidos);
 *   - logado (v5.89.0): tudo o que o Monitor precisa depois do login (inicial + moldura da área
 *     logada + Firestore + a página), seguindo as importações estáticas de cada arquivo;
 *   - v5.89.0 (WEB-PERF-03): o Firestore NÃO pode voltar para a lista inicial.
 * Tamanhos em gzip, como trafegam na rede.
 */
import { readFileSync, readdirSync, existsSync } from 'node:fs';
import { gzipSync } from 'node:zlib';
import { join, resolve } from 'node:path';
import { fileURLToPath } from 'node:url';

// v5.89.0: inicial 300 -> 180 (medido 143 KB sem o Firestore e sem a moldura da área logada)
export const BUDGET_KB = { initial: 180, chunk: 60, css: 20, loggedIn: 350 };
const KNOWN_BIG = /^vendor-(echarts|firebase|firestore|react)-/;
/** Arquivos que só podem ser baixados depois do login (ou adiantados fora do caminho da 1ª tela). */
export const AFTER_LOGIN_ONLY = /^(vendor-firestore|firestoreKit|AppShell)-/;
/** Pontos de entrada do Monitor depois do login, pelo começo do nome do arquivo. */
const LOGGED_IN_ENTRIES = /^(AppShell|firestoreKit|deviceRepository|MonitorPage)-/;

/** Fecho das importações ESTÁTICAS (`from"./x.js"` / `import"./x.js"`) a partir de alguns arquivos. */
export function staticClosure(dist, entries) {
  const seen = new Set();
  const stack = [...entries];
  while (stack.length) {
    const f = stack.pop();
    if (seen.has(f)) continue;
    seen.add(f);
    const src = readFileSync(join(dist, 'assets', f), 'utf8');
    for (const m of src.matchAll(/(?:from|import)\s*"\.\/([^"]+\.js)"/g)) stack.push(m[1]);
  }
  return [...seen];
}

export function gzKB(buf) { return gzipSync(buf, { level: 9 }).length / 1024; }

export function analyze(dist) {
  const html = readFileSync(join(dist, 'index.html'), 'utf8');
  const initialFiles = [...html.matchAll(/<(?:script[^>]+src|link[^>]+rel="modulepreload"[^>]+href)="\/assets\/([^"]+\.js)"/g)].map((m) => m[1]);
  const assets = readdirSync(join(dist, 'assets'));
  const size = (f) => gzKB(readFileSync(join(dist, 'assets', f)));
  const initial = initialFiles.reduce((s, f) => s + size(f), 0);
  const chunks = assets.filter((f) => f.endsWith('.js') && !initialFiles.includes(f) && !KNOWN_BIG.test(f)).map((f) => ({ f, kb: size(f) }));
  const css = assets.filter((f) => f.endsWith('.css')).reduce((s, f) => s + size(f), 0);
  const loggedInFiles = staticClosure(dist, [...initialFiles, ...assets.filter((f) => LOGGED_IN_ENTRIES.test(f))]);
  const loggedIn = loggedInFiles.reduce((s, f) => s + size(f), 0);
  const problems = [];
  const leaked = staticClosure(dist, initialFiles).filter((f) => AFTER_LOGIN_ONLY.test(f));
  if (leaked.length) problems.push(`a 1ª tela voltou a baixar o que é só da área logada: ${leaked.join(', ')}`);
  if (loggedIn > BUDGET_KB.loggedIn) problems.push(`logado ${loggedIn.toFixed(1)} KB > ${BUDGET_KB.loggedIn} KB`);
  if (initial > BUDGET_KB.initial) problems.push(`inicial ${initial.toFixed(1)} KB > ${BUDGET_KB.initial} KB`);
  for (const c of chunks) if (c.kb > BUDGET_KB.chunk) problems.push(`${c.f} ${c.kb.toFixed(1)} KB > ${BUDGET_KB.chunk} KB`);
  if (css > BUDGET_KB.css) problems.push(`css ${css.toFixed(1)} KB > ${BUDGET_KB.css} KB`);
  return { initialFiles, initial, chunks, css, loggedIn, loggedInFiles, problems };
}

if (process.argv[1] && resolve(process.argv[1]) === fileURLToPath(import.meta.url)) {
  const dist = resolve(process.argv[2] ?? 'dist');
  if (!existsSync(join(dist, 'index.html'))) { console.error('budget: dist/index.html não existe (rode o build).'); process.exit(1); }
  const r = analyze(dist);
  const maior = [...r.chunks].sort((a, b) => b.kb - a.kb)[0];
  console.log(`budget: inicial ${r.initial.toFixed(1)} KB gzip (${r.initialFiles.length} arquivos; limite ${BUDGET_KB.initial}) | Monitor logado ${r.loggedIn.toFixed(1)} KB (${r.loggedInFiles.length} arquivos; limite ${BUDGET_KB.loggedIn}) | css ${r.css.toFixed(1)} KB | maior página ${maior ? `${maior.f} ${maior.kb.toFixed(1)} KB` : '-'} (limite ${BUDGET_KB.chunk})`);
  if (r.problems.length) { console.error('budget: ACIMA DO LIMITE -> ' + r.problems.join('; ')); process.exit(1); }
  console.log('budget: OK');
}
