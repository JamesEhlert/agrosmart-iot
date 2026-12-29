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
    // web 5.90.0 (WEB-ENV-01): o site confere a configuração ao abrir. Os testes usam identificadores de
    // mentira bem formados (o Firebase é falso), para o resultado não depender dos valores padrão do `env.ts`.
    define: {
      'import.meta.env.VITE_AWS_API_BASE_URL': JSON.stringify(FAKE_API),
      'import.meta.env.VITE_FIREBASE_API_KEY': JSON.stringify('e2e-chave-de-mentira'),
      'import.meta.env.VITE_FIREBASE_APP_ID': JSON.stringify('1:1000000001:web:e2e'),
      // 6 dígitos de propósito: um número com cara de remetente real (10 a 13 dígitos) o exportador do
      // público troca por zeros, e zeros são justamente o valor de exemplo que a conferência da
      // configuração (WEB-ENV-01) recusa. Com ele a cópia pública abriria a tela de configuração em todo cenário.
      'import.meta.env.VITE_FIREBASE_MESSAGING_SENDER_ID': JSON.stringify('100001'),
      'import.meta.env.VITE_FIREBASE_PROJECT_ID': JSON.stringify('agrosmart-e2e'),
      'import.meta.env.VITE_FIREBASE_AUTH_DOMAIN': JSON.stringify('agrosmart-e2e.test'),
      'import.meta.env.VITE_FIREBASE_STORAGE_BUCKET': JSON.stringify('agrosmart-e2e.test'),
    },
  }),
);
