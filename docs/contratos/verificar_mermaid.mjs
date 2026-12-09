// AgroSmart V5 - confere a sintaxe de TODOS os diagramas Mermaid da documentacao (DOC-CI-01, repo 1.8.0).
// O GitHub desenha os blocos ```mermaid; um erro de sintaxe (ex.: `;` numa mensagem de sequencia) vira
// um quadro de erro na pagina, sem ninguem perceber. Aqui cada bloco passa pelo `mermaid.parse` (o analisador oficial da
// biblioteca que o GitHub usa para desenhar), num DOM simulado (jsdom), sem navegador e sem rede.
// Uso (desta pasta): node verificar_mermaid.mjs ../..     (raiz do repositorio)
import fs from "node:fs";
import path from "node:path";
import { JSDOM } from "jsdom";

const raiz = path.resolve(process.argv[2] || "../..");
const IGNORAR = new Set(["node_modules", ".git", "dist", "build", ".pio", "coverage"]);

const dom = new JSDOM("<!doctype html><html><body></body></html>", { pretendToBeVisual: true });
globalThis.window = dom.window;
globalThis.document = dom.window.document;
// O DOMPurify (usado pelo mermaid) so ganha addHook se `window` ja existir quando ele carrega:
// por isso ele e o mermaid sao importados DEPOIS do DOM simulado.
globalThis.DOMPurify = (await import("dompurify")).default(dom.window);
const mermaid = (await import("mermaid")).default;
mermaid.initialize({ startOnLoad: false });

function arquivosMd(dir, out = []) {
  for (const e of fs.readdirSync(dir, { withFileTypes: true })) {
    if (IGNORAR.has(e.name)) continue;
    const p = path.join(dir, e.name);
    if (e.isDirectory()) arquivosMd(p, out);
    else if (e.name.endsWith(".md")) out.push(p);
  }
  return out;
}

let ok = 0;
const erros = [];
for (const f of arquivosMd(raiz)) {
  const texto = fs.readFileSync(f, "utf8");
  for (const m of texto.matchAll(/```mermaid\r?\n([\s\S]*?)```/g)) {
    const linha = texto.slice(0, m.index).split("\n").length;
    try {
      await mermaid.parse(m[1]);
      ok++;
    } catch (e) {
      const msg = String(e?.message || e).split("\n").slice(0, 3).join(" | ");
      erros.push(`${path.relative(raiz, f).split(path.sep).join("/")}:${linha}: ${msg}`);
    }
  }
}
for (const e of erros) console.log("ERRO " + e);
console.log(`diagramas Mermaid conferidos: ${ok + erros.length} | com erro: ${erros.length}`);
process.exit(erros.length ? 1 : 0);
