#!/usr/bin/env node
/**
 * scripts/medir-abertura.mjs — web 5.90.0 (WEB-PERF-03, CI-08)
 *
 * Mede, em laboratório, quanto tempo as duas telas públicas levam para aparecer num celular
 * simulado: CPU 4x mais lenta, rede de 1,6 Mbps com 150 ms de atraso (o perfil "4G lento" usado
 * pelo Lighthouse), tela de 390 x 844, cache vazio a cada execução. Usa o build de produção
 * (`dist/`), servido aqui mesmo pelo `vite preview`; pedidos para fora de localhost são barrados,
 * então nada toca a nuvem.
 *
 * Uso:  npm run build && npm run perf:lab            (3 execuções por tela; o build precisa da
 *                                                     configuração real, veja o README)
 *       node scripts/medir-abertura.mjs --runs 5
 *
 * Saída: mediana e faixa de LCP (maior pintura), FCP (primeira pintura), CLS (deslocamento de
 * layout) e KB de código e de fontes baixados. É medida de laboratório: serve para comparar
 * versões na mesma máquina, não é o que um usuário real vê. Não falha o build (a variação entre
 * máquinas é grande); o que trava regressão de peso é o `check-budget.mjs`.
 */
import { spawn } from 'node:child_process';
import { existsSync } from 'node:fs';
import { fileURLToPath } from 'node:url';
import { chromium } from '@playwright/test';

const PORT = 4409;
const BASE = `http://localhost:${PORT}`;
const PATHS = ['/login', '/sobre'];
const runsArg = process.argv.indexOf('--runs');
const RUNS = Math.max(1, Math.min(9, Number(process.argv[runsArg + 1]) || 3));

if (!existsSync(new URL('../dist/index.html', import.meta.url))) {
  console.error('medir-abertura: falta o build. Rode "npm run build" antes.');
  process.exit(1);
}

const median = (a) => [...a].sort((x, y) => x - y)[Math.floor(a.length / 2)];
const sec = (ms) => (ms / 1000).toFixed(2).replace('.', ',');

async function waitForServer() {
  for (let i = 0; i < 60; i++) {
    try {
      const r = await fetch(`${BASE}/`);
      if (r.ok) return;
    } catch {
      // ainda subindo
    }
    await new Promise((r) => setTimeout(r, 250));
  }
  throw new Error('o servidor de prévia não respondeu');
}

async function measure(browser, path) {
  const ctx = await browser.newContext({ viewport: { width: 390, height: 844 }, isMobile: true, hasTouch: true });
  const page = await ctx.newPage();
  await ctx.route('**/*', (r) => (r.request().url().startsWith(BASE) ? r.continue() : r.abort()));
  const cdp = await ctx.newCDPSession(page);
  const sizes = new Map();
  const types = new Map();
  await cdp.send('Network.enable');
  cdp.on('Network.responseReceived', (e) => types.set(e.requestId, e.type));
  cdp.on('Network.loadingFinished', (e) => sizes.set(e.requestId, e.encodedDataLength));
  await cdp.send('Network.emulateNetworkConditions', {
    offline: false, latency: 150, downloadThroughput: (1.6 * 1024 * 1024) / 8, uploadThroughput: (750 * 1024) / 8,
  });
  await cdp.send('Emulation.setCPUThrottlingRate', { rate: 4 });
  await page.addInitScript(() => {
    const m = (globalThis.__m = { lcp: 0, cls: 0, fcp: 0 });
    new PerformanceObserver((l) => { for (const e of l.getEntries()) m.lcp = e.startTime; })
      .observe({ type: 'largest-contentful-paint', buffered: true });
    new PerformanceObserver((l) => { for (const e of l.getEntries()) if (!e.hadRecentInput) m.cls += e.value; })
      .observe({ type: 'layout-shift', buffered: true });
    new PerformanceObserver((l) => { for (const e of l.getEntries()) if (e.name === 'first-contentful-paint') m.fcp = e.startTime; })
      .observe({ type: 'paint', buffered: true });
  });
  await page.goto(BASE + path, { waitUntil: 'load' });
  await page.waitForTimeout(6000);
  const m = await page.evaluate(() => globalThis.__m);
  // build sem configuração (valores de exemplo): o site mostra a tela "Configuração do site incompleta"
  // e o tempo medido seria o dela, não o do login
  const semConfiguracao = (await page.locator('[data-testid="config-problems"]').count()) > 0;
  let js = 0;
  let font = 0;
  for (const [id, n] of sizes) {
    if (types.get(id) === 'Script') js += n;
    if (types.get(id) === 'Font') font += n;
  }
  await ctx.close();
  return { ...m, js, font, semConfiguracao };
}

// o vite é chamado direto pelo node (sem `npx`) para o `kill` do fim alcançar o processo certo
const viteBin = fileURLToPath(new URL('../node_modules/vite/bin/vite.js', import.meta.url));
const server = spawn(process.execPath, [viteBin, 'preview', '--port', String(PORT), '--strictPort'], {
  cwd: fileURLToPath(new URL('..', import.meta.url)),
  stdio: 'ignore',
});
let exitCode = 0;
try {
  await waitForServer();
  const browser = await chromium.launch();
  console.log(`medir-abertura: celular simulado (CPU 4x, 1,6 Mbps, 150 ms), ${RUNS} execuções a frio por tela`);
  for (const path of PATHS) {
    const runs = [];
    for (let i = 0; i < RUNS; i++) runs.push(await measure(browser, path));
    if (runs.some((r) => r.semConfiguracao)) {
      throw new Error(
        'o build está com valores de exemplo (o site abre na tela "Configuração do site incompleta"). ' +
          'Crie o .env a partir do .env.example, rode `npm run build` e meça de novo.',
      );
    }
    const col = (k) => runs.map((r) => r[k]);
    console.log(
      `${path.padEnd(7)} LCP ${sec(median(col('lcp')))} s (${sec(Math.min(...col('lcp')))} a ${sec(Math.max(...col('lcp')))})` +
        ` | FCP ${sec(median(col('fcp')))} s | CLS ${Math.max(...col('cls')).toFixed(3)}` +
        ` | código ${(median(col('js')) / 1024).toFixed(0)} KB | fontes ${(median(col('font')) / 1024).toFixed(0)} KB`,
    );
  }
  await browser.close();
} catch (err) {
  console.error(`medir-abertura: ${err instanceof Error ? err.message : String(err)}`);
  exitCode = 1;
} finally {
  server.kill();
}
process.exit(exitCode);
