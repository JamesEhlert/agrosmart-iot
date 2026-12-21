/**
 * DOC-PRINTS-01: configuração do Playwright só para os prints gerados por código
 * (`npm run prints`). O site sobe igual ao do teste de ponta a ponta (`e2e/vite.e2e.config.ts`, com o
 * Firebase e a API de mentira). Um worker só: as cenas gravam a lista `telas.json` em sequência.
 * Não roda no CI (CI-ECO-01).
 */
import { defineConfig } from '@playwright/test';

export default defineConfig({
  testDir: '.',
  testMatch: /.*\.prints\.ts$/,
  timeout: 60_000,
  expect: { timeout: 10_000 },
  fullyParallel: false,
  workers: 1,
  retries: 0,
  reporter: 'list',
  use: {
    baseURL: 'http://localhost:5199',
    locale: 'pt-BR',
    timezoneId: 'America/Sao_Paulo',
    colorScheme: 'dark',
    trace: 'off',
    screenshot: 'off',
  },
  projects: [
    // Computador: tela Full HD comum, em 1x (arquivo leve para o README).
    { name: 'computador', use: { viewport: { width: 1440, height: 900 }, deviceScaleFactor: 1 } },
    // Celular: tamanho de um celular comum em 2x (nítido sem ficar pesado).
    { name: 'celular', use: { viewport: { width: 390, height: 844 }, deviceScaleFactor: 2, isMobile: true, hasTouch: true } },
  ],
  webServer: {
    command: 'npx vite --config e2e/vite.e2e.config.ts',
    cwd: '../..',
    url: 'http://localhost:5199',
    reuseExistingServer: true,
    timeout: 120_000,
  },
});
