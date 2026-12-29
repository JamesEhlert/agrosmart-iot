/**
 * Web v5.90.0 — WEB-ENV-01: a configuração pública do site é conferida antes de montar a tela.
 * O resultado traz só o nome da variável e o tipo do problema, nunca o valor.
 */
import { readFileSync } from 'node:fs';
import { dirname, resolve } from 'node:path';
import { fileURLToPath } from 'node:url';
import { createElement } from 'react';
import { renderToStaticMarkup } from 'react-dom/server';
import { describe, expect, it } from 'vitest';
import { checkEnvConfig, type EnvConfigShape } from '../shared/config/envCheck';
import { EnvConfig } from '../shared/config/env';
import { ConfigErrorScreen } from '../app/ConfigErrorScreen';

/**
 * Configuração bem formada, com identificadores inventados. De propósito eles NÃO têm o formato dos reais
 * (endereço `execute-api`, identificador `N:NNN:web:hex`): o exportador do repositório público troca esse formato por
 * valores de exemplo, e aí este arquivo testaria outra coisa na cópia pública.
 */
function good(): EnvConfigShape {
  return {
    aws: { apiBaseUrl: 'https://api.agrosmart.test/prod' },
    firebase: {
      apiKey: 'chave-publica-de-teste-0123456789',
      appId: '1:1234567890:web:teste',
      messagingSenderId: '1234567890',
      projectId: 'meu-projeto-teste',
      authDomain: 'meu-projeto-teste.firebaseapp.com',
      storageBucket: 'meu-projeto-teste.firebasestorage.app',
    },
  };
}

function withApi(url: string): EnvConfigShape {
  return { ...good(), aws: { apiBaseUrl: url } };
}

function withFirebase(patch: Partial<EnvConfigShape['firebase']>): EnvConfigShape {
  const g = good();
  return { ...g, firebase: { ...g.firebase, ...patch } };
}

describe('WEB-ENV-01: conferência da configuração', () => {
  it('configuração bem formada não acusa nada, no build e no servidor de desenvolvimento', () => {
    expect(checkEnvConfig(good(), false)).toEqual([]);
    expect(checkEnvConfig(good(), true)).toEqual([]);
  });

  it('os valores de exemplo do repositório público são reconhecidos como "ainda de exemplo"', () => {
    const publicDefaults: EnvConfigShape = {
      aws: { apiBaseUrl: 'https://your-api-id.execute-api.us-east-2.amazonaws.com/prod' },
      firebase: {
        apiKey: 'YOUR_FIREBASE_WEB_API_KEY',
        appId: 'YOUR_FIREBASE_APP_ID',
        messagingSenderId: '000000000000',
        projectId: 'agrosmart-v5',
        authDomain: 'agrosmart-v5.firebaseapp.com',
        storageBucket: 'agrosmart-v5.firebasestorage.app',
      },
    };
    expect(checkEnvConfig(publicDefaults, true)).toEqual([
      { variable: 'VITE_AWS_API_BASE_URL', kind: 'placeholder' },
      { variable: 'VITE_FIREBASE_API_KEY', kind: 'placeholder' },
      { variable: 'VITE_FIREBASE_APP_ID', kind: 'placeholder' },
      { variable: 'VITE_FIREBASE_MESSAGING_SENDER_ID', kind: 'placeholder' },
    ]);
  });

  it('endereço da API: só https no build; http só no servidor de desenvolvimento', () => {
    expect(checkEnvConfig(withApi('http://api.e2e.invalid'), true)).toEqual([]);
    expect(checkEnvConfig(withApi('http://localhost:3000'), true)).toEqual([]);
    expect(checkEnvConfig(withApi('http://api.exemplo.test'), false)).toEqual([
      { variable: 'VITE_AWS_API_BASE_URL', kind: 'invalid' },
    ]);
  });

  it.each([
    ['vazio', ''],
    ['sem protocolo', 'api.agrosmart.test/prod'],
    ['protocolo que executa código', 'javascript:alert(1)'],
    ['outro protocolo', 'ftp://abc123.exemplo.test/prod'],
    ['com usuário e senha', 'https://usuario:senha@abc123.exemplo.test/prod'],
    ['com parâmetros', 'https://abc123.exemplo.test/prod?token=abc'],
    ['com âncora', 'https://abc123.exemplo.test/prod#x'],
  ])('endereço da API recusado: %s', (_nome, url) => {
    expect(checkEnvConfig(withApi(url), true)).toEqual([{ variable: 'VITE_AWS_API_BASE_URL', kind: 'invalid' }]);
  });

  it('identificadores do Firebase: vazio, com espaço ou fora do formato são acusados pelo nome da variável', () => {
    expect(checkEnvConfig(withFirebase({ apiKey: '' }), false)).toEqual([{ variable: 'VITE_FIREBASE_API_KEY', kind: 'invalid' }]);
    expect(checkEnvConfig(withFirebase({ apiKey: 'chave com espaco 123' }), false)).toEqual([
      { variable: 'VITE_FIREBASE_API_KEY', kind: 'invalid' },
    ]);
    expect(checkEnvConfig(withFirebase({ messagingSenderId: 'abc' }), false)).toEqual([
      { variable: 'VITE_FIREBASE_MESSAGING_SENDER_ID', kind: 'invalid' },
    ]);
    expect(checkEnvConfig(withFirebase({ projectId: 'Projeto Com Maiúscula' }), false)).toEqual([
      { variable: 'VITE_FIREBASE_PROJECT_ID', kind: 'invalid' },
    ]);
    expect(checkEnvConfig(withFirebase({ authDomain: 'https://meu-projeto.firebaseapp.com' }), false)).toEqual([
      { variable: 'VITE_FIREBASE_AUTH_DOMAIN', kind: 'invalid' },
    ]);
    expect(checkEnvConfig(withFirebase({ storageBucket: 'sem-ponto' }), false)).toEqual([
      { variable: 'VITE_FIREBASE_STORAGE_BUCKET', kind: 'invalid' },
    ]);
  });

  it('o resultado nunca carrega o valor (um valor errado pode ser um segredo colado no lugar errado)', () => {
    const secret = 'SEGREDO-colado-por-engano com espaco';
    const problems = checkEnvConfig(withFirebase({ apiKey: secret, appId: secret }), false);
    expect(problems).toHaveLength(2);
    expect(JSON.stringify(problems)).not.toContain('SEGREDO');
    const html = renderToStaticMarkup(createElement(ConfigErrorScreen, { problems }));
    expect(html).not.toContain('SEGREDO');
    expect(html).toContain('VITE_FIREBASE_API_KEY');
    expect(html).toContain('vazia ou em formato inválido');
  });

  it('a tela lista cada variável com o motivo e diz como resolver', () => {
    const html = renderToStaticMarkup(
      createElement(ConfigErrorScreen, {
        problems: [
          { variable: 'VITE_AWS_API_BASE_URL', kind: 'placeholder' },
          { variable: 'VITE_FIREBASE_PROJECT_ID', kind: 'invalid' },
        ],
      }),
    );
    expect(html).toContain('Configuração do site incompleta');
    expect(html).toContain('ainda com o valor de exemplo');
    expect(html).toContain('npx playwright test --headed');
    expect(html).toContain('role="alert"');
  });

  it('os valores padrão embutidos no env.ts estão bem formados: ou valem (site real) ou são os de exemplo (repositório público)', () => {
    const problems = checkEnvConfig(EnvConfig, false);
    expect(problems.filter((p) => p.kind === 'invalid')).toEqual([]);
    if (problems.length > 0) {
      expect(problems.map((p) => p.variable)).toContain('VITE_AWS_API_BASE_URL');
    }
  });

  it('os identificadores de mentira dos testes de ponta a ponta passam na conferência, NESTA cópia do repositório', () => {
    // O exportador do repositório público troca valores com cara de identificador real por valores de
    // exemplo. Se ele trocar um dos valores de mentira do `e2e/vite.e2e.config.ts`, todo cenário de ponta a
    // ponta da cópia pública abriria a tela "Configuração do site incompleta". Este teste roda nas duas
    // cópias e acusa isso em segundos, com o nome da variável.
    const here = dirname(fileURLToPath(import.meta.url));
    const config = readFileSync(resolve(here, '../../e2e/vite.e2e.config.ts'), 'utf8');
    const fixtures = readFileSync(resolve(here, '../../e2e/fixtures.ts'), 'utf8');
    const fakeApi = /export const FAKE_API = '([^']+)'/.exec(fixtures)?.[1] ?? '';
    const defined = new Map<string, string>();
    for (const m of config.matchAll(/'import\.meta\.env\.(VITE_[A-Z_]+)': JSON\.stringify\(('([^']*)'|FAKE_API)\)/g)) {
      defined.set(m[1], m[2] === 'FAKE_API' ? fakeApi : m[3]);
    }
    expect([...defined.keys()].sort()).toEqual([
      'VITE_AWS_API_BASE_URL',
      'VITE_FIREBASE_API_KEY',
      'VITE_FIREBASE_APP_ID',
      'VITE_FIREBASE_AUTH_DOMAIN',
      'VITE_FIREBASE_MESSAGING_SENDER_ID',
      'VITE_FIREBASE_PROJECT_ID',
      'VITE_FIREBASE_STORAGE_BUCKET',
    ]);
    const e2eConfig: EnvConfigShape = {
      aws: { apiBaseUrl: defined.get('VITE_AWS_API_BASE_URL') ?? '' },
      firebase: {
        apiKey: defined.get('VITE_FIREBASE_API_KEY') ?? '',
        appId: defined.get('VITE_FIREBASE_APP_ID') ?? '',
        messagingSenderId: defined.get('VITE_FIREBASE_MESSAGING_SENDER_ID') ?? '',
        projectId: defined.get('VITE_FIREBASE_PROJECT_ID') ?? '',
        authDomain: defined.get('VITE_FIREBASE_AUTH_DOMAIN') ?? '',
        storageBucket: defined.get('VITE_FIREBASE_STORAGE_BUCKET') ?? '',
      },
    };
    // os testes de ponta a ponta rodam no servidor de desenvolvimento (por isso `http` vale)
    expect(checkEnvConfig(e2eConfig, true)).toEqual([]);
  });
});
