// Monta o poster de 1 pagina (PORT-08) em PDF e PNG, em portugues e em ingles, a partir de poster.html e textos.json.
// Uso, com o Playwright instalado: node docs/poster/gerar_poster.mjs
// Depois, reduza os PNGs a 256 cores (Pillow: quantize) e aprove o sha256 dos 4 arquivos no exportador.
// O PDF e para imprimir (A4); o PNG, para LinkedIn e README. As fontes vem do Google Fonts e ficam embutidas no PDF.
import { readFileSync, writeFileSync, rmSync } from 'node:fs';
import { createRequire } from 'node:module';
import { dirname, join } from 'node:path';
import { fileURLToPath, pathToFileURL } from 'node:url';

const { chromium } = createRequire(import.meta.url)('playwright');
const pasta = dirname(fileURLToPath(import.meta.url));
const ler = (nome) => readFileSync(join(pasta, nome), 'utf8');

/** Uma fileira de mudas; altura e inclinacao variam por posicao, sempre igual a cada rodada. */
function mudas() {
  const uma = (x, i) => {
    const a = 34 + ((i * 17) % 20);
    const y = 978 + ((i * 7) % 9);
    return `<g transform="translate(${x} ${y})" stroke="#1d5a24" stroke-width="3" fill="#3f9a45"><path d="M0 0 V${-a}" fill="none"/>`
      + `<path d="M0 ${-a * 0.45} q-24 -4 -28 -22 q24 -2 28 22z"/><path d="M0 ${-a * 0.7} q22 -4 26 -20 q-22 -2 -26 20z"/>`
      + `<path d="M0 ${-a} q-11 -14 0 -26 q11 12 0 26z"/></g>`;
  };
  return [92, 168, 246, 322, 400, 476, 552, 628].map(uma).join('');
}

function montar(t) {
  const camadas = t.camadas.map(([titulo, texto, numero, legenda], i) =>
    `<div class="camada c${i + 1}"><h2>${titulo}</h2><p>${texto}</p><div class="prova"><b>${numero}</b><span>${legenda}</span></div></div>`).join('');
  const valores = { ...t, camadas, mudas: mudas(), qr: ler('qr-sobre.svg') };
  return ler('poster.html').replace(/\{\{(\w+)\}\}/g, (_, chave) => {
    if (!(chave in valores)) throw new Error(`falta o texto "${chave}"`);
    return valores[chave];
  });
}

const navegador = await chromium.launch();
try {
  for (const [idioma, t] of Object.entries(JSON.parse(ler('textos.json')))) {
    const temporario = join(pasta, `.poster.${idioma}.html`);
    writeFileSync(temporario, montar(t));
    try {
      const pagina = await navegador.newPage({ viewport: { width: 1240, height: 1754 }, deviceScaleFactor: 1.5 });
      await pagina.goto(pathToFileURL(temporario).href, { waitUntil: 'networkidle' });
      await pagina.evaluate(() => document.fonts.ready);
      if (!(await pagina.evaluate(() => document.fonts.check('800 40px Archivo')))) throw new Error('a fonte Archivo nao carregou');
      await pagina.screenshot({ path: join(pasta, `poster.${idioma}.png`) });
      await pagina.pdf({ path: join(pasta, `poster.${idioma}.pdf`), width: '210mm', height: '297mm', printBackground: true, scale: 0.64, margin: { top: 0, bottom: 0, left: 0, right: 0 } });
      await pagina.close();
    } finally {
      rmSync(temporario, { force: true });
    }
    console.log(`ok: poster.${idioma}.png e poster.${idioma}.pdf`);
  }
} finally {
  await navegador.close();
}
