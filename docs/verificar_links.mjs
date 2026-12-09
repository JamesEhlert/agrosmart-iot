// AgroSmart V5 - confere os links internos de toda a documentacao (.md) do repositorio.
// Link relativo para arquivo ou pasta que nao existe, ou ancora (#secao) que nao existe no
// arquivo de destino, reprova. Links externos (http/https/mailto) nao sao baixados.
// Uso: node docs/verificar_links.mjs [raiz]   (padrao: a pasta acima de docs/). Sem dependencias.
import { readFileSync, readdirSync, statSync, existsSync } from 'node:fs';
import { dirname, join, resolve, relative, sep } from 'node:path';
import { fileURLToPath } from 'node:url';

const RAIZ = resolve(process.argv[2] || join(dirname(fileURLToPath(import.meta.url)), '..'));
const IGNORA = new Set(['node_modules', '.git', 'dist', '.pio', 'coverage']);

function arquivosMd(dir, out = []) {
  for (const n of readdirSync(dir)) {
    if (IGNORA.has(n)) continue;
    const p = join(dir, n);
    if (statSync(p).isDirectory()) arquivosMd(p, out);
    else if (n.toLowerCase().endsWith('.md')) out.push(p);
  }
  return out;
}

// Mesma regra de ancora do GitHub: minusculas, tira pontuacao (mantem letras com acento, numeros,
// espaco, hifen e sublinhado), espaco vira hifen; titulos repetidos ganham -1, -2...
function ancoras(md) {
  const vistos = new Map(), out = new Set();
  let emCodigo = false;
  for (const linha of md.split('\n')) {
    if (/^\s*```/.test(linha)) { emCodigo = !emCodigo; continue; }
    const m = !emCodigo && linha.match(/^#{1,6}\s+(.*?)\s*#*\s*$/);
    if (!m) continue;
    const texto = m[1].replace(/`/g, '').replace(/\[([^\]]*)\]\([^)]*\)/g, '$1');
    let slug = texto.toLowerCase().replace(/[^\p{L}\p{N}\s_-]/gu, '').replace(/\s/g, '-');
    const n = vistos.get(slug) || 0;
    vistos.set(slug, n + 1);
    out.add(n ? slug + '-' + n : slug);
  }
  return out;
}

let erros = 0, total = 0;
const cacheAncoras = new Map();
for (const arq of arquivosMd(RAIZ)) {
  const md = readFileSync(arq, 'utf8').replace(/```[\s\S]*?```/g, '');
  for (const m of md.matchAll(/\]\(([^)\s]+)(?:\s+"[^"]*")?\)/g)) {
    const alvo = m[1];
    if (/^(https?:|mailto:)/i.test(alvo)) continue;
    total++;
    const [caminho, ancora] = alvo.split('#');
    const destino = caminho ? resolve(dirname(arq), decodeURIComponent(caminho)) : arq;
    const onde = relative(RAIZ, arq).split(sep).join('/');
    if (!existsSync(destino)) { erros++; console.log('QUEBRADO  ' + onde + ' -> ' + alvo); continue; }
    if (ancora && destino.toLowerCase().endsWith('.md')) {
      if (!cacheAncoras.has(destino)) cacheAncoras.set(destino, ancoras(readFileSync(destino, 'utf8')));
      if (!cacheAncoras.get(destino).has(decodeURIComponent(ancora).toLowerCase())) {
        erros++; console.log('ANCORA    ' + onde + ' -> ' + alvo);
      }
    }
  }
}
console.log('links internos conferidos: ' + total + ' | com problema: ' + erros);
process.exit(erros ? 1 : 0);
