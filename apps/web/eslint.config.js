/**
 * eslint.config.js — web 5.89.0 (CI-04)
 * Regras de qualidade além do `tsc`: armadilhas de TypeScript, regras dos hooks do React e
 * acessibilidade (jsx-a11y). `npm run lint` falha com qualquer aviso (`--max-warnings 0`), então
 * um comentário `eslint-disable` só entra com o motivo escrito ao lado.
 */
import js from '@eslint/js';
import globals from 'globals';
import tseslint from 'typescript-eslint';
import reactHooks from 'eslint-plugin-react-hooks';
import jsxA11y from 'eslint-plugin-jsx-a11y';

export default tseslint.config(
  { ignores: ['dist/**', 'node_modules/**', 'test-results/**', 'playwright-report/**', 'public/**', 'rules-tests/**'] },
  {
    files: ['src/**/*.{ts,tsx}', 'e2e/**/*.ts', '*.config.ts'],
    extends: [js.configs.recommended, ...tseslint.configs.recommended],
    languageOptions: { ecmaVersion: 2022, sourceType: 'module', globals: { ...globals.browser } },
    plugins: { 'react-hooks': reactHooks, 'jsx-a11y': jsxA11y },
    linterOptions: { reportUnusedDisableDirectives: 'error' },
    rules: {
      ...reactHooks.configs.recommended.rules,
      ...jsxA11y.flatConfigs.recommended.rules,
      eqeqeq: ['error', 'always', { null: 'ignore' }],
      '@typescript-eslint/no-non-null-assertion': 'error',
      '@typescript-eslint/no-unused-vars': ['error', { argsIgnorePattern: '^_', varsIgnorePattern: '^_', caughtErrors: 'none' }],
      'no-empty': ['error', { allowEmptyCatch: true }],
      // o site só fala pelo registro de diagnóstico (que mascara dados); nada de console solto
      'no-console': 'error',
      // confirmação e aviso só pelo padrão do site (Dialog e avisos flutuantes), nunca as caixas do navegador
      'no-alert': 'error',
    },
  },
  {
    // web 5.90.0 (WEB-ARCH-01): as camadas só importam "para baixo": app -> pages -> features -> shared.
    // `features/` e `shared/` não conhecem `app/` nem `pages/`; `shared/` não conhece `features/`.
    files: ['src/features/**/*.{ts,tsx}'],
    rules: {
      'no-restricted-imports': ['error', { patterns: [{
        regex: '^(\\.\\./)+(app|pages)/',
        message: 'features/ não importa de app/ nem de pages/ (camada de cima). Mova o contrato para a feature ou para shared/.',
      }] }],
    },
  },
  {
    files: ['src/shared/**/*.{ts,tsx}'],
    rules: {
      'no-restricted-imports': ['error', { patterns: [{
        regex: '^(\\.\\./)+(app|pages|features)/',
        message: 'shared/ não importa de app/, pages/ nem features/ (camadas de cima).',
      }] }],
    },
  },
  {
    // Testes: `!` e `any` são aceitos (o teste falha sozinho se a suposição estiver errada)
    files: ['src/test/**/*.{ts,tsx}', 'e2e/**/*.ts', '*.config.ts'],
    languageOptions: { globals: { ...globals.node } },
    rules: {
      'no-console': 'off',
      '@typescript-eslint/no-non-null-assertion': 'off',
      '@typescript-eslint/no-explicit-any': 'off',
      '@typescript-eslint/ban-ts-comment': 'off',
    },
  },
  {
    files: ['scripts/**/*.mjs', '*.config.js'],
    extends: [js.configs.recommended],
    languageOptions: { ecmaVersion: 2022, sourceType: 'module', globals: { ...globals.node } },
  },
);
