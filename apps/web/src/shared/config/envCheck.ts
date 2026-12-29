/**
 * ARQUIVO: src/shared/config/envCheck.ts
 * PROJETO: AgroSmart Precision IoT V5 — Web
 * VERSÃO: v5.90.0 (WEB-ENV-01)
 * PROPÓSITO: Conferir a configuração pública do site (endereço da API e identificadores do Firebase)
 *            antes de montar a tela. O `env.ts` só aplicava valores padrão: quem clonava o
 *            repositório público e rodava sem `.env` via um login que falhava sem dizer por quê.
 *
 * Regras de segurança:
 * - o resultado traz só o NOME da variável e o tipo do problema, nunca o valor (um valor errado pode
 *   ser um segredo colado no lugar errado);
 * - `http://` só é aceito no servidor de desenvolvimento; num build de produção o endereço da API
 *   precisa ser `https://`, sem usuário/senha, sem parâmetros.
 * Função pura: não lê `import.meta.env`, não escreve nada.
 */

export type EnvProblemKind = 'placeholder' | 'invalid';

export interface EnvProblem {
  /** Nome da variável `VITE_…` que resolve o problema. */
  variable: string;
  kind: EnvProblemKind;
}

export interface EnvConfigShape {
  aws: { apiBaseUrl: string };
  firebase: {
    apiKey: string;
    appId: string;
    messagingSenderId: string;
    projectId: string;
    authDomain: string;
    storageBucket: string;
  };
}

/** Marcas dos valores de exemplo que o repositório público traz no lugar dos reais. */
const PLACEHOLDER = /your[-_]|^YOUR_|<[^>]*>|^0+$|example\.(com|org|net)$/i;
const HOSTNAME = /^(?=.{1,253}$)([a-z0-9]([a-z0-9-]{0,61}[a-z0-9])?\.)+[a-z][a-z0-9-]{0,61}[a-z0-9]$/i;
const PROJECT_ID = /^[a-z][a-z0-9-]{4,28}[a-z0-9]$/;

function isPlaceholder(value: string): boolean {
  return PLACEHOLDER.test(value);
}

function checkApiBaseUrl(value: string, dev: boolean): EnvProblemKind | null {
  if (!value) return 'invalid';
  let url: URL;
  try {
    url = new URL(value);
  } catch {
    return 'invalid';
  }
  if (isPlaceholder(url.hostname)) return 'placeholder';
  if (url.username || url.password || url.search || url.hash) return 'invalid';
  if (url.protocol === 'https:') return null;
  // servidor de desenvolvimento e testes de ponta a ponta (API de mentira em http)
  if (url.protocol === 'http:' && dev) return null;
  return 'invalid';
}

function checkText(value: string, pattern: RegExp): EnvProblemKind | null {
  if (!value || /\s/.test(value)) return 'invalid';
  if (isPlaceholder(value)) return 'placeholder';
  return pattern.test(value) ? null : 'invalid';
}

/**
 * Lista o que está errado na configuração. Lista vazia = pode montar o site.
 * `dev` = servidor de desenvolvimento (`import.meta.env.DEV`).
 */
export function checkEnvConfig(config: EnvConfigShape, dev: boolean): EnvProblem[] {
  const problems: EnvProblem[] = [];
  const add = (variable: string, kind: EnvProblemKind | null) => {
    if (kind) problems.push({ variable, kind });
  };
  add('VITE_AWS_API_BASE_URL', checkApiBaseUrl(config.aws.apiBaseUrl, dev));
  add('VITE_FIREBASE_API_KEY', checkText(config.firebase.apiKey, /^[A-Za-z0-9_-]{10,}$/));
  add('VITE_FIREBASE_APP_ID', checkText(config.firebase.appId, /^[A-Za-z0-9:_-]{6,}$/));
  add('VITE_FIREBASE_MESSAGING_SENDER_ID', checkText(config.firebase.messagingSenderId, /^\d{6,}$/));
  add('VITE_FIREBASE_PROJECT_ID', checkText(config.firebase.projectId, PROJECT_ID));
  add('VITE_FIREBASE_AUTH_DOMAIN', checkText(config.firebase.authDomain, HOSTNAME));
  add('VITE_FIREBASE_STORAGE_BUCKET', checkText(config.firebase.storageBucket, HOSTNAME));
  return problems;
}

export function describeEnvProblem(kind: EnvProblemKind): string {
  return kind === 'placeholder' ? 'ainda com o valor de exemplo' : 'vazia ou em formato inválido';
}
