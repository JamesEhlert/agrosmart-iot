/**
 * TA-06 (web 5.81.0): teste de ponta a ponta do site com o Firebase e a API simulados.
 * Nunca toca a produção: o site sobe pelo `e2e/vite.e2e.config.ts` e todo pedido para fora do
 * `localhost` é bloqueado e registrado (o teste falha se algum for para um endereço real).
 *   npm run test:e2e            (computador e celular)
 * No CI: workflow do site (`web.yml` no repositório público; no de origem, o check do site nos PRs).
 */
import { defineConfig, devices } from '@playwright/test';

export default defineConfig({
  testDir: './e2e',
  testMatch: /.*\.e2e\.ts$/,
  timeout: 45_000,
  expect: { timeout: 10_000 },
  fullyParallel: true,
  forbidOnly: !!process.env.CI,
  retries: 0,
  workers: process.env.CI ? 2 : undefined,
  reporter: 'list',
  use: {
    baseURL: 'http://localhost:5199',
    locale: 'pt-BR',
    timezoneId: 'America/Sao_Paulo',
    colorScheme: 'dark',
    trace: 'off',
    screenshot: 'only-on-failure',
  },
  projects: [
    { name: 'computador', use: { viewport: { width: 1440, height: 900 } } },
    { name: 'celular', use: { ...devices['Pixel 7'] } },
  ],
  webServer: {
    command: 'npx vite --config e2e/vite.e2e.config.ts',
    url: 'http://localhost:5199',
    reuseExistingServer: !process.env.CI,
    timeout: 120_000,
  },
});
