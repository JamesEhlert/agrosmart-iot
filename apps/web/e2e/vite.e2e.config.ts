/**
 * TA-06 (web 5.81.0): o MESMO site, com o Firebase trocado pelas versões de mentira de `e2e/fakes/`
 * e a API apontada para um endereço que não existe (`.invalid`, o Playwright responde no lugar).
 * Só o `playwright.config.ts` usa este arquivo; o build de produção usa o `vite.config.ts`, que não
 * conhece os falsos (guarda WEB-581-02).
 */
import { defineConfig, mergeConfig } from 'vite';
import { fileURLToPath } from 'node:url';
import base from '../vite.config';
import { FAKE_API } from './fixtures';

const fake = (name: string) => fileURLToPath(new URL(`./fakes/${name}.ts`, import.meta.url));

export default mergeConfig(
  base,
  defineConfig({
    mode: 'development',
    server: { port: 5199, strictPort: true, open: false },
    resolve: {
      alias: [
        { find: /^firebase\/app$/, replacement: fake('firebase-app') },
        { find: /^firebase\/auth$/, replacement: fake('firebase-auth') },
        { find: /^firebase\/firestore$/, replacement: fake('firebase-firestore') },
      ],
    },
    optimizeDeps: { exclude: ['firebase'] },
    define: { 'import.meta.env.VITE_AWS_API_BASE_URL': JSON.stringify(FAKE_API) },
  }),
);
